"""Pulse Air - multi-sensor simulator.

Generates SIMULATED air-quality readings for three sensors and sends them to the
Flask API. This is NOT real sensor data. It runs as its own process and talks to
the backend only through HTTP, so it works independently of the Flask app.

Examples (run from the simulator folder, Flask must be running):
    python sensor_simulator.py                           # all sensors, a reading every 5 s
    python sensor_simulator.py --interval 30             # a reading every 30 s
    python sensor_simulator.py --interval 10 --speed 5   # 5x faster than real time
    python sensor_simulator.py --sensors SIM-001,SIM-002 --count 20
    python sensor_simulator.py --scenario poor           # force a pollution episode
    python sensor_simulator.py --episode-scale 0.1       # conditions change quickly
Stop with Ctrl+C.
"""
import argparse
import logging
import math
import os
import random
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

import requests
from dotenv import load_dotenv

import simulation_config as cfg

load_dotenv(Path(__file__).resolve().parent / ".env")
log = logging.getLogger("simulator")


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def hour_of_day(moment: datetime) -> float:
    return moment.hour + moment.minute / 60 + moment.second / 3600


def rush_factor(hour: float) -> float:
    """About 1 at the morning (8:30) and evening (19:00) rush hours, near 0 otherwise."""
    morning = math.exp(-0.5 * ((hour - 8.5) / 1.5) ** 2)
    evening = math.exp(-0.5 * ((hour - 19.0) / 2.0) ** 2)
    return morning + evening


def weighted_choice(rng: random.Random, pairs):
    total = sum(weight for _, weight in pairs)
    point = rng.random() * total
    running = 0.0
    for item, weight in pairs:
        running += weight
        if point <= running:
            return item
    return pairs[-1][0]


# ---------------------------------------------------------------------------
# The data generator (no network code in here)
# ---------------------------------------------------------------------------
class SimulatedSensor:
    """Produces plausible readings for one sensor.

    The true state of the air (pm25, co, no2, temperature, humidity) moves smoothly:
    each value drifts toward a target that depends on the current condition and the
    time of day. The values the sensor REPORTS are the true state plus measurement
    noise, which is what a later Kalman filter will have to remove.
    """

    def __init__(self, profile, rng, scenario="auto", episode_scale=1.0, start_time=None):
        self.profile = profile
        self.rng = rng
        self.scenario = scenario
        self.episode_scale = episode_scale
        self.regime = (
            weighted_choice(rng, cfg.START_REGIME_WEIGHTS) if scenario == "auto" else scenario
        )

        start_time = start_time or datetime.now()
        hour = hour_of_day(start_time)
        rush = rush_factor(hour)
        # Start in equilibrium so the first readings are not a warm-up transient.
        self.pm25 = self._pm25_target(rush)
        self.pm_ratio = cfg.PM_RATIO_MEAN
        self.co = self._co_target(rush)
        self.no2 = self._no2_target(rush)
        self.temperature = self._temperature_target(hour)
        self.humidity = self._humidity_target()

    # --- targets: where each quantity is heading ---
    def _pm25_target(self, rush):
        return self.profile.pm25_levels[self.regime] + self.profile.rush_gain * rush

    def _co_target(self, rush):
        return self.profile.co_base + self.profile.co_traffic * rush + 0.004 * self.pm25

    def _no2_target(self, rush):
        return self.profile.no2_base + self.profile.no2_traffic * rush + 0.10 * self.pm25

    def _temperature_target(self, hour):
        # Coolest around 03:00, warmest around 15:00.
        daily = cfg.TEMP_AMPLITUDE_C * math.sin(2 * math.pi * (hour - 9.0) / 24.0)
        return cfg.TEMP_MEAN_C + self.profile.temp_offset + daily

    def _humidity_target(self):
        # Humidity falls when it is warmer than average and rises when cooler.
        return 60.0 + self.profile.humidity_offset - 2.2 * (self.temperature - cfg.TEMP_MEAN_C)

    # --- condition episodes ---
    def _update_regime(self, dt):
        if self.scenario != "auto":
            self.regime = self.scenario
            return
        mean_seconds = cfg.MEAN_EPISODE_MINUTES[self.regime] * 60.0 * self.episode_scale
        if self.rng.random() < 1 - math.exp(-dt / mean_seconds):
            self.regime = weighted_choice(self.rng, cfg.REGIME_TRANSITIONS[self.regime])

    # --- one reading ---
    def step(self, sim_time: datetime, dt: float) -> dict:
        """Advance the simulated environment by `dt` seconds and return one reading."""
        rng = self.rng
        profile = self.profile
        hour = hour_of_day(sim_time)
        rush = rush_factor(hour)
        wobble = math.sqrt(dt / 10.0)
        self._update_regime(dt)

        # Particulate matter: drift toward the target, small wobble, rare short spikes.
        k_pm = 1 - math.exp(-dt / cfg.PM_RELAX_SECONDS)
        self.pm25 += k_pm * (self._pm25_target(rush) - self.pm25)
        self.pm25 += self.pm25 * cfg.PROCESS_NOISE_REL * wobble * rng.gauss(0, 1)
        if rng.random() < profile.spikes_per_hour * dt / 3600.0:
            self.pm25 *= 1 + rng.uniform(0.3, 0.8)
        self.pm25 = clamp(self.pm25, 1.0, 900.0)
        self.pm_ratio = clamp(
            self.pm_ratio + 0.05 * (cfg.PM_RATIO_MEAN - self.pm_ratio) + 0.02 * wobble * rng.gauss(0, 1),
            1.25, 2.4,
        )

        # Gases follow traffic and particulate levels.
        k_gas = 1 - math.exp(-dt / cfg.GAS_RELAX_SECONDS)
        self.co += k_gas * (self._co_target(rush) - self.co) + 0.01 * wobble * rng.gauss(0, 1)
        self.co = clamp(self.co, 0.05, 20.0)
        self.no2 += k_gas * (self._no2_target(rush) - self.no2) + 0.6 * wobble * rng.gauss(0, 1)
        self.no2 = clamp(self.no2, 1.0, 400.0)

        # Weather changes slowly.
        k_weather = 1 - math.exp(-dt / cfg.WEATHER_RELAX_SECONDS)
        self.temperature += k_weather * (self._temperature_target(hour) - self.temperature)
        self.temperature += 0.03 * wobble * rng.gauss(0, 1)
        self.humidity += k_weather * (self._humidity_target() - self.humidity)
        self.humidity += 0.1 * wobble * rng.gauss(0, 1)
        self.humidity = clamp(self.humidity, 15.0, 98.0)

        # What the sensor reports: the true state plus measurement noise.
        pm25 = self.pm25 * (1 + rng.gauss(0, cfg.PM_MEASUREMENT_NOISE_REL))
        pm10 = self.pm25 * self.pm_ratio * (1 + rng.gauss(0, cfg.PM_MEASUREMENT_NOISE_REL))
        pm10 = max(pm10, pm25)  # PM10 includes PM2.5, so it cannot be smaller
        co = self.co + rng.gauss(0, cfg.CO_MEASUREMENT_NOISE)
        no2 = self.no2 + rng.gauss(0, cfg.NO2_MEASUREMENT_NOISE)
        temperature = self.temperature + rng.gauss(0, cfg.TEMP_MEASUREMENT_NOISE)
        humidity = self.humidity + rng.gauss(0, cfg.HUMIDITY_MEASUREMENT_NOISE)

        limits = cfg.SAFE_LIMITS
        return {
            "pm25": round(clamp(pm25, *limits["pm25"]), 1),
            "pm10": round(clamp(pm10, *limits["pm10"]), 1),
            "co": round(clamp(co, *limits["co"]), 2),
            "no2": round(clamp(no2, *limits["no2"]), 1),
            "temperature": round(clamp(temperature, *limits["temperature"]), 1),
            "humidity": round(clamp(humidity, *limits["humidity"]), 1),
        }


# ---------------------------------------------------------------------------
# Talking to the backend
# ---------------------------------------------------------------------------
@dataclass
class SendResult:
    outcome: str          # stored | duplicate | rejected | error | unreachable
    detail: str = ""
    attempts: int = 1


class ApiClient:
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.backend_up = True

    def wait_for_backend(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        announced = False
        while True:
            try:
                if self.session.get(f"{self.base_url}/health", timeout=3).status_code == 200:
                    return True
            except requests.RequestException:
                pass
            if time.monotonic() >= deadline:
                return False
            if not announced:
                log.warning("Backend not reachable yet at %s, waiting up to %d s...",
                            self.base_url, timeout)
                announced = True
            time.sleep(2)

    def register_sensor(self, profile) -> str:
        """Register a sensor. It is fine if it already exists."""
        response = self.session.post(
            f"{self.base_url}/sensors",
            json={"sensor_id": profile.sensor_id, "location": profile.location},
            timeout=cfg.REQUEST_TIMEOUT_SECONDS,
        )
        if response.status_code == 201:
            return "registered"
        if response.status_code == 409:
            return "already registered"
        raise RuntimeError(
            f"Could not register {profile.sensor_id}: HTTP {response.status_code} {response.text[:200]}"
        )

    def send_reading(self, payload: dict) -> SendResult:
        """POST one reading. Network failures are retried with the SAME reading_id.

        If the server stored a reading but the reply was lost, the retry is answered
        with DUPLICATE_READING, which proves the reading arrived (and is never stored twice).
        Retries are skipped while the backend is known to be down, to avoid stalling.
        """
        retries = cfg.MAX_RETRIES if self.backend_up else 0
        attempt = 0
        while True:
            attempt += 1
            try:
                response = self.session.post(
                    f"{self.base_url}/sensor/data", json=payload,
                    timeout=cfg.REQUEST_TIMEOUT_SECONDS,
                )
            except requests.RequestException as exc:
                if attempt <= retries:
                    time.sleep(cfg.RETRY_BACKOFF_SECONDS * attempt)
                    continue
                self.backend_up = False
                return SendResult("unreachable", exc.__class__.__name__, attempt)
            self.backend_up = True
            return self._interpret(response, attempt)

    @staticmethod
    def _interpret(response, attempts: int) -> SendResult:
        try:
            body = response.json()
        except ValueError:
            body = {}
        error = (body.get("error") or {}) if isinstance(body, dict) else {}
        code = error.get("code", "")

        if response.status_code == 201:
            return SendResult("stored", "", attempts)
        if response.status_code == 409 and code == "DUPLICATE_READING":
            return SendResult("duplicate", "already stored", attempts)

        detail = code or f"HTTP {response.status_code}"
        if error.get("details"):
            detail += f" {error['details']}"
        if response.status_code >= 500:
            return SendResult("error", detail, attempts)
        return SendResult("rejected", detail, attempts)


# ---------------------------------------------------------------------------
# Running the simulation
# ---------------------------------------------------------------------------
class SensorRunner:
    """One simulated sensor plus its schedule and counters."""

    def __init__(self, sensor: SimulatedSensor, interval: float, sim_start: datetime):
        self.sensor = sensor
        self.interval = interval        # simulated seconds represented by one reading
        self.sim_time = sim_start       # the simulated clock of this sensor
        self.next_due = 0.0
        self.last_timestamp = None
        self.ticks = 0
        self.counts = {"stored": 0, "duplicate": 0, "rejected": 0, "error": 0, "unreachable": 0}


class Simulation:
    def __init__(self, api: ApiClient, runners, interval: float, speed: float, count: int):
        self.api = api
        self.runners = runners
        self.wait = interval / speed    # real seconds between readings of one sensor
        self.count = count              # readings per sensor, 0 = run until Ctrl+C

    def run(self) -> None:
        start = time.monotonic()
        # Stagger the sensors so their requests do not all arrive at the same moment.
        for index, runner in enumerate(self.runners):
            runner.next_due = start + index * self.wait / len(self.runners)

        active = list(self.runners)
        while active:
            runner = min(active, key=lambda r: r.next_due)
            delay = runner.next_due - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            self._tick(runner)

            if self.count and runner.ticks >= self.count:
                active.remove(runner)
                continue
            runner.next_due += self.wait
            if runner.next_due < time.monotonic() - self.wait:
                runner.next_due = time.monotonic()   # fell far behind: skip ahead, do not flood

    def _tick(self, runner: SensorRunner) -> None:
        sensor = runner.sensor
        values = sensor.step(runner.sim_time, runner.interval)
        runner.sim_time += timedelta(seconds=runner.interval)
        runner.ticks += 1

        # Real UTC time, whole seconds, and always later than this sensor's previous reading.
        now = datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)
        if runner.last_timestamp is not None and now <= runner.last_timestamp:
            now = runner.last_timestamp + timedelta(seconds=1)
        runner.last_timestamp = now

        payload = {
            "reading_id": f"{sensor.profile.sensor_id}-{uuid.uuid4().hex}",
            "sensor_id": sensor.profile.sensor_id,
            "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            **values,
        }
        result = self.api.send_reading(payload)
        runner.counts[result.outcome] += 1
        self._log(runner, values, result)

    @staticmethod
    def _log(runner: SensorRunner, v: dict, result: SendResult) -> None:
        line = (
            f"{runner.sensor.profile.sensor_id} #{runner.ticks} "
            f"PM2.5={v['pm25']} PM10={v['pm10']} CO={v['co']} NO2={v['no2']} "
            f"T={v['temperature']} H={v['humidity']} [{runner.sensor.regime}]"
        )
        retry_note = f" (after {result.attempts} attempts)" if result.attempts > 1 else ""
        if result.outcome == "stored":
            log.info("%s stored%s", line, retry_note)
        elif result.outcome == "duplicate":
            log.warning("%s already stored on the server%s", line, retry_note)
        elif result.outcome == "rejected":
            log.error("%s REJECTED: %s", line, result.detail)
        elif result.outcome == "error":
            log.error("%s SERVER ERROR: %s", line, result.detail)
        else:
            log.warning("%s NOT SENT: backend unreachable (%s)", line, result.detail)


def print_summary(runners, started: float) -> None:
    log.info("---- Summary after %.0f s ----", time.monotonic() - started)
    for runner in runners:
        c = runner.counts
        log.info(
            "%s: %d readings | stored=%d duplicate=%d rejected=%d server_error=%d not_sent=%d",
            runner.sensor.profile.sensor_id, runner.ticks,
            c["stored"], c["duplicate"], c["rejected"], c["error"], c["unreachable"],
        )


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------
def env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return float(default)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Send SIMULATED air-quality readings to the Pulse Air API.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__.split("Examples", 1)[1].join(["Examples", ""]) if __doc__ else "",
    )
    parser.add_argument("--api-url", default=os.getenv("API_BASE_URL", cfg.DEFAULT_API_BASE_URL))
    parser.add_argument(
        "--interval", type=float, default=env_float("INTERVAL_SECONDS", cfg.DEFAULT_INTERVAL_SECONDS),
        help="simulated seconds between readings of one sensor; presets are "
             f"{', '.join(str(i) for i in cfg.INTERVAL_PRESETS)} (default {cfg.DEFAULT_INTERVAL_SECONDS})",
    )
    parser.add_argument(
        "--speed", type=float, default=env_float("SPEED", 1.0),
        help="simulation speed multiplier: 2 sends readings twice as often (default 1)",
    )
    parser.add_argument("--sensors", default="",
                        help="comma-separated sensor IDs to run (default: all three)")
    parser.add_argument("--scenario", choices=("auto",) + cfg.REGIMES, default="auto",
                        help="auto = conditions change by themselves; or force one condition")
    parser.add_argument("--episode-scale", type=float, default=1.0,
                        help="multiplies the length of condition episodes; 0.1 = ten times shorter")
    parser.add_argument("--count", type=int, default=0,
                        help="readings per sensor before stopping (default 0 = until Ctrl+C)")
    parser.add_argument("--seed", type=int, default=None,
                        help="random seed, to repeat a run exactly")
    parser.add_argument("--model", choices=("delhi", "legacy"), default=cfg.DEFAULT_MODEL,
                        help="delhi = calibrated on real CPCB Delhi stations (default); "
                             "legacy = the original normal/moderate/poor model")
    parser.add_argument("--month", type=int, default=None,
                        help="delhi model only: simulate the typical conditions of this month (1-12) "
                             "instead of the current month, e.g. --month 12 for winter smog")
    parser.add_argument("--profile-file", default=None,
                        help="delhi model only: path to delhi_profile.json (default: next to this script)")
    parser.add_argument("--no-empty-sensor", action="store_true",
                        help=f"do not register the empty sensor {cfg.EMPTY_SENSOR_ID}")
    parser.add_argument("--log-file", default=None,
                        help="also write the log to this file, for example logs/simulator.log")
    args = parser.parse_args()

    if args.interval <= 0:
        parser.error("--interval must be greater than 0")
    if args.speed <= 0:
        parser.error("--speed must be greater than 0")
    if args.interval / args.speed < cfg.MIN_SEND_INTERVAL_SECONDS:
        parser.error(
            f"--interval divided by --speed must be at least {cfg.MIN_SEND_INTERVAL_SECONDS:g} s "
            f"(got {args.interval / args.speed:g} s)"
        )
    if args.episode_scale <= 0:
        parser.error("--episode-scale must be greater than 0")
    if args.count < 0:
        parser.error("--count must be 0 or more")
    if args.month is not None and not 1 <= args.month <= 12:
        parser.error("--month must be between 1 and 12")

    known = {profile.sensor_id: profile for profile in cfg.SENSOR_PROFILES}
    if args.sensors.strip():
        wanted = list(dict.fromkeys(s.strip() for s in args.sensors.split(",") if s.strip()))
        unknown = [s for s in wanted if s not in known]
        if unknown:
            parser.error(f"unknown sensor(s): {', '.join(unknown)}. Available: {', '.join(known)}")
        args.profiles = [known[s] for s in wanted]
    else:
        args.profiles = list(cfg.SENSOR_PROFILES)
    return args


def setup_logging(log_file) -> None:
    log.setLevel(logging.INFO)
    log.propagate = False
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(logging.Formatter(
        "%(asctime)s [SIMULATED] %(levelname)-7s %(message)s", datefmt="%H:%M:%S"))
    log.addHandler(console)
    if log_file:
        path = Path(log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        file_handler.setFormatter(logging.Formatter("%(asctime)s [SIMULATED] %(levelname)-7s %(message)s"))
        log.addHandler(file_handler)


def main() -> int:
    args = parse_args()
    setup_logging(args.log_file)

    seed = args.seed if args.seed is not None else random.SystemRandom().randrange(1_000_000)
    api = ApiClient(args.api_url)
    runners = []
    started = time.monotonic()

    try:
        log.info("All data from this program is SIMULATED, not real sensor data.")
        log.info("Target API: %s", api.base_url)
        if not api.wait_for_backend(cfg.STARTUP_WAIT_SECONDS):
            log.error("Cannot reach the backend at %s. Is Flask running (python app.py in the backend folder)?",
                      api.base_url)
            return 1

        delhi = None
        if args.model == "delhi":
            import delhi_model
            try:
                delhi = delhi_model.DelhiProfile.load(args.profile_file)
            except delhi_model.ProfileError as exc:
                log.error("%s", exc)
                return 1
            log.info("Delhi model: statistics from %s (SIMULATED values, not real measurements)", delhi.path)

        for profile in args.profiles:
            log.info("Sensor %s: %s (%s)", profile.sensor_id, api.register_sensor(profile), profile.location)
        if not args.no_empty_sensor:
            empty = cfg.SensorProfile.empty()
            log.info("Sensor %s: %s (%s) - stays empty, no readings are sent",
                     empty.sensor_id, api.register_sensor(empty), empty.location)

        if delhi:   # Delhi seasons and rush hours follow India Standard Time
            sim_start = datetime.now(timezone.utc).replace(tzinfo=None) + delhi_model.IST_OFFSET
        else:
            sim_start = datetime.now()
        for index, profile in enumerate(args.profiles):
            rng = random.Random(seed * 1000 + index)
            if delhi:
                sensor = delhi_model.DelhiSensor(profile, rng, delhi, args.scenario, sim_start, args.month)
            else:
                sensor = SimulatedSensor(profile, rng, args.scenario, args.episode_scale, sim_start)
            runners.append(SensorRunner(sensor, args.interval, sim_start))

        wait = args.interval / args.speed
        log.info("Random seed %d (use --seed %d to repeat this run)", seed, seed)
        log.info("Starting %d sensor(s): one reading every %g simulated s = every %g real s | scenario=%s | %s",
                 len(runners), args.interval, wait, args.scenario,
                 f"{args.count} readings each" if args.count else "press Ctrl+C to stop")
        started = time.monotonic()
        Simulation(api, runners, args.interval, args.speed, args.count).run()
    except KeyboardInterrupt:
        log.info("Stopped by user (Ctrl+C).")
    except (RuntimeError, requests.RequestException) as exc:
        log.error("%s", exc)
        return 1

    if runners:
        print_summary(runners, started)
    return 0


if __name__ == "__main__":
    sys.exit(main())
