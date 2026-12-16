#!/usr/bin/env python3
"""Publish read-only SMART health and temperature for one configured drive."""

import argparse
import json
import subprocess
import sys


def publish(broker, topic, payload, retain=False):
    command = ["mosquitto_pub", "-h", broker, "-t", topic, "-m", payload]
    if retain:
        command.append("-r")
    subprocess.run(command, check=True, timeout=10)


def main(broker, host, drive, device_type=None, label="SSD", id_prefix="", health_only=False):
    # smartctl uses a bitmask exit code. Health failure can produce valid JSON.
    command = ["/usr/sbin/smartctl", "-j", "-H"]
    if device_type:
        command.extend(["-d", device_type])
    else:
        command.extend(["-n", "standby"])
    if not health_only:
        command.append("-A")
    result = subprocess.run(
        [*command, drive],
        capture_output=True, text=True, timeout=30, check=False,
    )
    report = json.loads(result.stdout)
    passed = report.get("smart_status", {}).get("passed")
    if not isinstance(passed, bool):
        print(f"No SMART health reading for {drive} (smartctl exit {result.returncode})", file=sys.stderr)
        return

    temperature = report.get("temperature", {}).get("current")
    readings = [
        ("health", "binary_sensor", f"{label} SMART", "OFF" if passed else "ON", {"device_class": "problem"}),
    ]
    if not health_only and isinstance(temperature, (int, float)):
        readings.append(("temperature", "sensor", f"{label} Temperature", temperature, {
            "device_class": "temperature", "unit_of_measurement": "°C", "state_class": "measurement",
        }))

    for metric, domain, name, value, options in readings:
        unique_id = f"{host}_smart_{id_prefix}{metric}"
        state_topic = f"homeinfra/monitoring/smart/{host}/{id_prefix}{metric}"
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("broker")
    parser.add_argument("host")
    parser.add_argument("drive")
    parser.add_argument("--device-type")
    parser.add_argument("--label", default="SSD")
    parser.add_argument("--id-prefix", default="")
    parser.add_argument("--health-only", action="store_true")
    main(**vars(parser.parse_args()))
