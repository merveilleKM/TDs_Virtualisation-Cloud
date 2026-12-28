import json
import logging
import os
import uuid
from datetime import datetime, timezone

import pika
from flask import Flask, jsonify, request
from flask_cors import CORS
from pymongo import DESCENDING, MongoClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [API] %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
CORS(app)

# Configuration via environment variables
RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "localhost")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
RABBITMQ_USER = os.getenv("RABBITMQ_USER", "guest")
RABBITMQ_PASSWORD = os.getenv("RABBITMQ_PASSWORD", "guest")
RABBITMQ_EXCHANGE = os.getenv("RABBITMQ_EXCHANGE", "sensors_exchange")
RAW_QUEUE = os.getenv("RAW_QUEUE", "sensor_raw")
RAW_ROUTING_KEY = os.getenv("RAW_ROUTING_KEY", "sensor.raw")

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
MONGO_DB = os.getenv("MONGO_DB", "emiot")

VALID_TYPES = {"temperature", "humidity", "air_quality"}
DEFAULT_UNITS = {
    "temperature": "celsius",
    "humidity": "percent",
    "air_quality": "aqi",
}

mongo_client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
db = mongo_client[MONGO_DB]
events_col = db["events"]
alerts_col = db["alerts"]


def publish_raw_event(event: dict) -> None:
    """Publish a raw sensor event to RabbitMQ (topic exchange -> sensor_raw queue)."""
    credentials = pika.PlainCredentials(RABBITMQ_USER, RABBITMQ_PASSWORD)
    params = pika.ConnectionParameters(
        host=RABBITMQ_HOST,
        port=RABBITMQ_PORT,
        credentials=credentials,
        connection_attempts=3,
        retry_delay=2,
        heartbeat=30,
        blocked_connection_timeout=10,
    )
    connection = pika.BlockingConnection(params)
    try:
        channel = connection.channel()
        channel.exchange_declare(
            exchange=RABBITMQ_EXCHANGE,
            exchange_type="topic",
            durable=True,
        )
        channel.queue_declare(queue=RAW_QUEUE, durable=True)
        channel.queue_bind(
            exchange=RABBITMQ_EXCHANGE,
            queue=RAW_QUEUE,
            routing_key=RAW_ROUTING_KEY,
        )
        channel.basic_publish(
            exchange=RABBITMQ_EXCHANGE,
            routing_key=RAW_ROUTING_KEY,
            body=json.dumps(event),
            properties=pika.BasicProperties(
                delivery_mode=2,  # persistent message
                content_type="application/json",
            ),
        )
    finally:
        connection.close()


def serialize_doc(doc: dict) -> dict:
    doc.pop("_id", None)
    return doc


@app.route("/api/health", methods=["GET"])
def health():
    mongo_status = "ok"
    rabbitmq_status = "ok"

    try:
        mongo_client.admin.command("ping")
    except Exception as exc:
        logger.warning("MongoDB health check failed: %s", exc)
        mongo_status = "error"

    try:
        credentials = pika.PlainCredentials(RABBITMQ_USER, RABBITMQ_PASSWORD)
        params = pika.ConnectionParameters(
            host=RABBITMQ_HOST,
            port=RABBITMQ_PORT,
            credentials=credentials,
            connection_attempts=1,
            socket_timeout=3,
        )
        conn = pika.BlockingConnection(params)
        conn.close()
    except Exception as exc:
        logger.warning("RabbitMQ health check failed: %s", exc)
        rabbitmq_status = "error"

    overall = "ok" if mongo_status == "ok" and rabbitmq_status == "ok" else "degraded"
    code = 200 if overall == "ok" else 503
    return jsonify({
        "status": overall,
        "mongodb": mongo_status,
        "rabbitmq": rabbitmq_status,
    }), code


@app.route("/api/events", methods=["POST"])
def create_event():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Invalid JSON body"}), 400

    sensor_id = payload.get("sensor_id")
    event_type = payload.get("type")
    value = payload.get("value")

    if not sensor_id or not isinstance(sensor_id, str):
        return jsonify({"error": "Field 'sensor_id' is required (string)"}), 400
    if event_type not in VALID_TYPES:
        return jsonify({
            "error": f"Field 'type' must be one of: {', '.join(sorted(VALID_TYPES))}"
        }), 400
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return jsonify({"error": "Field 'value' is required (number)"}), 400

    event = {
        "event_id": str(uuid.uuid4()),
        "sensor_id": sensor_id.strip(),
        "type": event_type,
        "value": float(value),
        "unit": payload.get("unit") or DEFAULT_UNITS[event_type],
        "timestamp": payload.get("timestamp")
        or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }

    try:
        publish_raw_event(event)
        logger.info("Published raw event %s (%s=%s)", event["event_id"], event_type, value)
    except Exception as exc:
        logger.error("Failed to publish event to RabbitMQ: %s", exc)
        return jsonify({"error": "Failed to publish event to message broker"}), 502

    return jsonify({
        "status": "accepted",
        "event": event,
    }), 202


@app.route("/api/events", methods=["GET"])
def list_events():
    event_type = request.args.get("type")
    anomaly_param = request.args.get("anomaly")
    try:
        limit = min(max(int(request.args.get("limit", "50")), 1), 500)
    except ValueError:
        return jsonify({"error": "Query parameter 'limit' must be an integer"}), 400

    query = {}
    if event_type:
        if event_type not in VALID_TYPES:
            return jsonify({
                "error": f"Invalid 'type'. Expected one of: {', '.join(sorted(VALID_TYPES))}"
            }), 400
        query["type"] = event_type

    if anomaly_param is not None:
        if anomaly_param.lower() == "true":
            query["is_anomaly"] = True
        elif anomaly_param.lower() == "false":
            query["is_anomaly"] = False
        else:
            return jsonify({"error": "Query parameter 'anomaly' must be 'true' or 'false'"}), 400

    try:
        cursor = events_col.find(query).sort("timestamp", DESCENDING).limit(limit)
        items = [serialize_doc(doc) for doc in cursor]
        return jsonify({"count": len(items), "events": items})
    except Exception as exc:
        logger.error("Failed to read events from MongoDB: %s", exc)
        return jsonify({"error": "Failed to read events from database"}), 502


@app.route("/api/events/latest", methods=["GET"])
def latest_events():
    try:
        latest = {}
        for event_type in sorted(VALID_TYPES):
            doc = events_col.find_one({"type": event_type}, sort=[("timestamp", DESCENDING)])
            latest[event_type] = serialize_doc(doc) if doc else None
        return jsonify({"latest": latest})
    except Exception as exc:
        logger.error("Failed to read latest events: %s", exc)
        return jsonify({"error": "Failed to read latest events from database"}), 502


@app.route("/api/alerts", methods=["GET"])
def list_alerts():
    event_type = request.args.get("type")
    try:
        limit = min(max(int(request.args.get("limit", "50")), 1), 500)
    except ValueError:
        return jsonify({"error": "Query parameter 'limit' must be an integer"}), 400

    query = {}
    if event_type:
        if event_type not in VALID_TYPES:
            return jsonify({
                "error": f"Invalid 'type'. Expected one of: {', '.join(sorted(VALID_TYPES))}"
            }), 400
        query["type"] = event_type

    try:
        cursor = alerts_col.find(query).sort("timestamp", DESCENDING).limit(limit)
        items = [serialize_doc(doc) for doc in cursor]
        return jsonify({"count": len(items), "alerts": items})
    except Exception as exc:
        logger.error("Failed to read alerts from MongoDB: %s", exc)
        return jsonify({"error": "Failed to read alerts from database"}), 502


@app.route("/api/stats", methods=["GET"])
def get_stats():
    try:
        total_events = events_col.count_documents({})
        total_alerts = alerts_col.count_documents({})
        by_type = {}
        for event_type in sorted(VALID_TYPES):
            by_type[event_type] = {
                "events": events_col.count_documents({"type": event_type}),
                "alerts": alerts_col.count_documents({"type": event_type}),
            }
        return jsonify({
            "total_events": total_events,
            "total_alerts": total_alerts,
            "by_type": by_type,
        })
    except Exception as exc:
        logger.error("Failed to compute stats: %s", exc)
        return jsonify({"error": "Failed to read stats from database"}), 502


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")))
