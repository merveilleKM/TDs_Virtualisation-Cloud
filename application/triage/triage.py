import json
import logging
import os
import time

import pika

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [TRIAGE] %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "localhost")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
RABBITMQ_USER = os.getenv("RABBITMQ_USER", "guest")
RABBITMQ_PASSWORD = os.getenv("RABBITMQ_PASSWORD", "guest")
RABBITMQ_EXCHANGE = os.getenv("RABBITMQ_EXCHANGE", "sensors_exchange")
RAW_QUEUE = os.getenv("RAW_QUEUE", "sensor_raw")
RAW_ROUTING_KEY = os.getenv("RAW_ROUTING_KEY", "sensor.raw")

VALID_TYPES = {"temperature", "humidity", "air_quality"}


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


def main():
    while True:
        connection = connect_rabbitmq()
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
            channel.basic_qos(prefetch_count=1)

            def callback(ch, method, properties, body):
                try:
                    event = json.loads(body.decode("utf-8"))
                except Exception as exc:
                    logger.error("Invalid JSON received, discarding: %s", exc)
                    ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
                    return

                event_type = event.get("type")
                if event_type not in VALID_TYPES:
                    logger.warning("Unknown event type '%s', discarding", event_type)
                    ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
                    return

                routing_key = f"sensor.{event_type}"
                ch.basic_publish(
                    exchange=RABBITMQ_EXCHANGE,
                    routing_key=routing_key,
                    body=json.dumps(event),
                    properties=pika.BasicProperties(
                        delivery_mode=2,
                        content_type="application/json",
                    ),
                )
                logger.info(
                    "Routed event %s (sensor=%s) -> %s",
                    event.get("event_id"),
                    event.get("sensor_id"),
                    routing_key,
                )
                ch.basic_ack(delivery_tag=method.delivery_tag)

            channel.basic_consume(queue=RAW_QUEUE, on_message_callback=callback)
            logger.info("Listening on queue '%s' (exchange '%s')...", RAW_QUEUE, RABBITMQ_EXCHANGE)
            channel.start_consuming()
        except KeyboardInterrupt:
            logger.info("Shutting down triage service.")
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
