import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone

import pika
from pymongo import MongoClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [AIR_QUALITY] %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "localhost")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
RABBITMQ_USER = os.getenv("RABBITMQ_USER", "guest")
RABBITMQ_PASSWORD = os.getenv("RABBITMQ_PASSWORD", "guest")
RABBITMQ_EXCHANGE = os.getenv("RABBITMQ_EXCHANGE", "sensors_exchange")
QUEUE_NAME = os.getenv("AIR_QUALITY_QUEUE", "sensor_air_quality")
ROUTING_KEY = os.getenv("AIR_QUALITY_ROUTING_KEY", "sensor.air_quality")

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
MONGO_DB = os.getenv("MONGO_DB", "emiot")

AIR_MIN = float(os.getenv("AIR_MIN", "0.0"))
AIR_MAX = float(os.getenv("AIR_MAX", "100.0"))


def connect_mongo():
    while True:
        try:
            client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
            client.admin.command("ping")
            logger.info("Connected to MongoDB (db=%s)", MONGO_DB)
            return client[MONGO_DB]
        except Exception as exc:
            logger.warning("MongoDB unavailable (%s), retrying in 3s...", exc)
            time.sleep(3)


def connect_rabbitmq():
    credentials = pika.PlainCredentials(RABBITMQ_USER, RABBITMQ_PASSWORD)
    params = pika.ConnectionParameters(
        host=RABBITMQ_HOST,
        port=RABBITMQ_PORT,
        credentials=credentials,
        heartbeat=60,
        blocked_connection_timeout=30,
    )
    while True:
        try:
            connection = pika.BlockingConnection(params)
            logger.info("Connected to RabbitMQ at %s:%s", RABBITMQ_HOST, RABBITMQ_PORT)
            return connection
        except Exception as exc:
            logger.warning("RabbitMQ unavailable (%s), retrying in 3s...", exc)
            time.sleep(3)


def process_event(db, event: dict) -> dict:
    value = float(event["value"])
    is_anomaly = value < AIR_MIN or value > AIR_MAX
    anomaly_reason = None
    if value < AIR_MIN:
        anomaly_reason = f"Air quality index too low ({value} < {AIR_MIN})"
    elif value > AIR_MAX:
        anomaly_reason = f"Air quality degraded ({value} > {AIR_MAX})"

    record = {
        "event_id": event.get("event_id") or str(uuid.uuid4()),
        "sensor_id": event.get("sensor_id", "unknown"),
        "type": "air_quality",
        "value": value,
        "unit": event.get("unit", "aqi"),
        "timestamp": event.get("timestamp")
        or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "processed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "is_anomaly": is_anomaly,
        "anomaly_reason": anomaly_reason,
        "threshold_min": AIR_MIN,
        "threshold_max": AIR_MAX,
    }

    db["events"].insert_one(dict(record))
    if is_anomaly:
        db["alerts"].insert_one(dict(record))
    return record


def main():
    db = connect_mongo()
    logger.info("Thresholds configured: min=%s, max=%s", AIR_MIN, AIR_MAX)

    while True:
        connection = connect_rabbitmq()
        try:
            channel = connection.channel()
            channel.exchange_declare(
                exchange=RABBITMQ_EXCHANGE,
                exchange_type="topic",
                durable=True,
            )
            channel.queue_declare(queue=QUEUE_NAME, durable=True)
            channel.queue_bind(
                exchange=RABBITMQ_EXCHANGE,
                queue=QUEUE_NAME,
                routing_key=ROUTING_KEY,
            )
            channel.basic_qos(prefetch_count=1)

            def callback(ch, method, properties, body):
                try:
                    event = json.loads(body.decode("utf-8"))
                    record = process_event(db, event)
                    logger.info(
                        "Stored event %s (sensor=%s, value=%s %s, anomaly=%s)",
                        record["event_id"],
                        record["sensor_id"],
                        record["value"],
                        record["unit"],
                        record["is_anomaly"],
                    )
                    ch.basic_ack(delivery_tag=method.delivery_tag)
                except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
                    logger.error("Invalid message payload, discarding: %s", exc)
                    ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
                except Exception as exc:
                    logger.error("Database error, requeueing message: %s", exc)
                    ch.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
                    time.sleep(2)

            channel.basic_consume(queue=QUEUE_NAME, on_message_callback=callback)
            logger.info("Listening on queue '%s' (key '%s')...", QUEUE_NAME, ROUTING_KEY)
            channel.start_consuming()
        except KeyboardInterrupt:
            logger.info("Shutting down air_quality service.")
            connection.close()
            break
        except Exception as exc:
            logger.error("Connection lost (%s), restarting in 3s...", exc)
            try:
                connection.close()
            except Exception:
                pass
            time.sleep(3)


if __name__ == "__main__":
    main()
