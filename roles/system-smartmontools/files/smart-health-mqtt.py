#!/usr/bin/env python3
"""Publish read-only SMART health and temperature for one configured drive."""

import json
import subprocess
import sys


def publish(broker, topic, payload, retain=False):
    command = ["mosquitto_pub", "-h", broker, "-t", topic, "-m", payload]
    if retain:
        command.append("-r")
    subprocess.run(command, check=True, timeout=10)


def main(broker, host, drive):
    # smartctl uses a bitmask exit code. Health failure can produce valid JSON.
    result = subprocess.run(
        ["/usr/sbin/smartctl", "-j", "-H", "-A", "-n", "standby", drive],
        capture_output=True, text=True, timeout=30, check=False,
    )
    report = json.loads(result.stdout)
    passed = report.get("smart_status", {}).get("passed")
    if not isinstance(passed, bool):
        print(f"No SMART health reading for {drive} (smartctl exit {result.returncode})", file=sys.stderr)
        return

    temperature = report.get("temperature", {}).get("current")
    readings = [
        ("health", "binary_sensor", "SSD SMART", "OFF" if passed else "ON", {"device_class": "problem"}),
    ]
    if isinstance(temperature, (int, float)):
        readings.append(("temperature", "sensor", "SSD Temperature", temperature, {
            "device_class": "temperature", "unit_of_measurement": "°C", "state_class": "measurement",
        }))

    for metric, domain, name, value, options in readings:
        unique_id = f"{host}_smart_{metric}"
        state_topic = f"homeinfra/monitoring/smart/{host}/{metric}"
        discovery = {
            "name": name,
            "unique_id": unique_id,
            "state_topic": state_topic,
            "expire_after": 900,
            "device": {"identifiers": [host], "name": host},
            **options,
        }
        publish(broker, f"homeassistant/{domain}/{unique_id}/config", json.dumps(discovery), retain=True)
        publish(broker, state_topic, str(value))


if __name__ == "__main__":
    main(*sys.argv[1:])
