import logging
import os
import random
import sys
from datetime import datetime, timezone

import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [SIMULATOR] %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)

API_URL = os.getenv("API_URL", "http://localhost:5000").rstrip("/")
EVENTS_PER_RUN = int(os.getenv("EVENTS_PER_RUN", "1"))
ANOMALY_PROBABILITY = float(os.getenv("ANOMALY_PROBABILITY", "0.25"))

SENSOR_CONFIG = {
    "temperature": {
        "unit": "celsius",
        "normal_range": (15.0, 29.0),
        "anomaly_ranges": [(0.0, 8.0), (37.0, 48.0)],
    },
    "humidity": {
        "unit": "percent",
        "normal_range": (35.0, 65.0),
        "anomaly_ranges": [(10.0, 25.0), (75.0, 95.0)],
    },
    "air_quality": {
        "unit": "aqi",
        "normal_range": (15.0, 85.0),
        "anomaly_ranges": [(110.0, 220.0)],
    },
}


def generate_event() -> dict:
    event_type = random.choice(list(SENSOR_CONFIG.keys()))
    cfg = SENSOR_CONFIG[event_type]

    if random.random() < ANOMALY_PROBABILITY:
        low, high = random.choice(cfg["anomaly_ranges"])
    else:
        low, high = cfg["normal_range"]

    value = round(random.uniform(low, high), 1)
    sensor_num = random.randint(1, 5)

    return {
        "sensor_id": f"sensor-{sensor_num:03d}",
        "type": event_type,
        "value": value,
        "unit": cfg["unit"],
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


def main() -> int:
    endpoint = f"{API_URL}/api/events"
    errors = 0

    for _ in range(EVENTS_PER_RUN):
        event = generate_event()
        try:
            response = requests.post(endpoint, json=event, timeout=10)
            if response.status_code in (200, 201, 202):
                logger.info("Sent event to %s: %s (HTTP %s)", endpoint, event, response.status_code)
            else:
                logger.error("API returned HTTP %s: %s", response.status_code, response.text)
                errors += 1
        except Exception as exc:
            logger.error("Failed to send event to %s: %s", endpoint, exc)
            errors += 1

    return 1 if errors > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
