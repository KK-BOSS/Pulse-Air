"""Pulse Air - simulated sensor.

Generates SIMULATED air-quality readings and sends them to the Flask API.
This is NOT real sensor data. It is meant for development until hardware
is integrated.

Examples (run from the simulator folder):
    python simulate_sensor.py
    python simulate_sensor.py --interval 2 --count 20
    python simulate_sensor.py --sensor-id SIM-002 --location "Simulated - Rooftop"
"""
import argparse
import math
import os
import random
import sys
import time
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

REQUEST_TIMEOUT = 10  # seconds


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class SimulatedSensor:
    """Produces plausible readings with a daily cycle, noise and rare spikes."""

    def __init__(self, seed: int | None = None):
        self.rng = random.Random(seed)
        self.pm25 = 30.0  # state, so consecutive readings change smoothly

    @staticmethod
    def _rush_factor(hour: float) -> float:
        """0..~1 bump around the morning (8:30) and evening (19:00) rush hours."""
        morning = math.exp(-(((hour - 8.5) / 2.0) ** 2))
        evening = math.exp(-(((hour - 19.0) / 2.5) ** 2))
        return morning + evening

    def next_reading(self) -> dict:
        now_local = datetime.now()
        hour = now_local.hour + now_local.minute / 60
        rush = self._rush_factor(hour)

        # PM2.5 drifts toward a rush-hour-dependent target, plus noise and rare spikes
        target = 30 + 25 * rush
        self.pm25 += 0.2 * (target - self.pm25) + self.rng.gauss(0, 2)
        if self.rng.random() < 0.02:
            self.pm25 += self.rng.uniform(20, 60)
        self.pm25 = clamp(self.pm25, 2, 500)

        pm10 = max(self.pm25 * self.rng.uniform(1.4, 1.9) + self.rng.gauss(0, 3), self.pm25)
        co = clamp(0.4 + 0.5 * rush + self.rng.gauss(0, 0.05), 0.1, 10)            # mg/m3
        no2 = clamp(20 + 25 * rush + self.rng.gauss(0, 3), 2, 400)                 # ug/m3
        temperature = 24 + 6 * math.sin(2 * math.pi * (hour - 9) / 24) + self.rng.gauss(0, 0.3)
        humidity = clamp(65 - 1.8 * (temperature - 24) + self.rng.gauss(0, 1.5), 15, 100)

        return {
            "pm25": round(self.pm25, 1),
            "pm10": round(pm10, 1),
            "co": round(co, 2),
            "no2": round(no2, 1),
            "temperature": round(temperature, 1),
            "humidity": round(humidity, 1),
        }


def register_sensor(api_url: str, sensor_id: str, location: str) -> None:
    """Register the sensor. It is fine if it already exists (HTTP 409)."""
    response = requests.post(
        f"{api_url}/sensors",
        json={"sensor_id": sensor_id, "location": location},
        timeout=REQUEST_TIMEOUT,
    )
    if response.status_code == 201:
        print(f"[SIMULATED] Registered new sensor '{sensor_id}'.")
    elif response.status_code == 409:
        print(f"[SIMULATED] Sensor '{sensor_id}' already registered, reusing it.")
    else:
        sys.exit(f"Could not register sensor: {response.status_code} {response.text}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Send SIMULATED readings to the Pulse Air API.")
    parser.add_argument("--api-url", default=os.getenv("API_BASE_URL", "http://127.0.0.1:5000/api"))
    parser.add_argument("--sensor-id", default=os.getenv("SENSOR_ID", "SIM-001"))
    parser.add_argument("--location", default=os.getenv("SENSOR_LOCATION", "Simulated - Test Lab"))
    parser.add_argument("--interval", type=float, default=float(os.getenv("INTERVAL_SECONDS", "5")),
                        help="seconds between readings (default 5)")
    parser.add_argument("--count", type=int, default=0,
                        help="number of readings to send, 0 = run until Ctrl+C")
    parser.add_argument("--seed", type=int, default=None, help="random seed for repeatable data")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    api_url = args.api_url.rstrip("/")

    if not args.sensor_id.upper().startswith("SIM"):
        print("Warning: simulated sensors should use an ID starting with 'SIM' "
              "so they are never mistaken for real hardware.")

    print(f"[SIMULATED] Target API: {api_url}")
    try:
        register_sensor(api_url, args.sensor_id, args.location)
    except requests.ConnectionError:
        sys.exit("Cannot reach the backend. Is Flask running (python app.py)?")

    sensor = SimulatedSensor(args.seed)
    sent = 0
    print(f"[SIMULATED] Sending a reading every {args.interval}s. Press Ctrl+C to stop.\n")

    try:
        while args.count == 0 or sent < args.count:
            reading = sensor.next_reading()
            payload = {
                "sensor_id": args.sensor_id,
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                **reading,
            }
            try:
                response = requests.post(f"{api_url}/sensor/data", json=payload, timeout=REQUEST_TIMEOUT)
                stamp = datetime.now().strftime("%H:%M:%S")
                if response.status_code == 201:
                    sent += 1
                    print(f"[SIMULATED] {stamp} #{sent} {args.sensor_id} "
                          f"PM2.5={reading['pm25']} PM10={reading['pm10']} CO={reading['co']} "
                          f"NO2={reading['no2']} T={reading['temperature']} H={reading['humidity']}")
                else:
                    print(f"[SIMULATED] {stamp} API rejected reading: {response.status_code} {response.text}")
            except requests.RequestException as exc:
                print(f"[SIMULATED] Could not send reading ({exc.__class__.__name__}). Will retry.")
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\n[SIMULATED] Stopped by user.")

    print(f"[SIMULATED] Done. {sent} reading(s) sent.")


if __name__ == "__main__":
    main()
    