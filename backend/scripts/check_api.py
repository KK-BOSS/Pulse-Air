"""Developer check for the API endpoints (Flask test client + temporary database).

Your real pulse_air.db is not touched.
Run from the backend folder:  python scripts/check_api.py
"""
import sys
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from config import Config  # noqa: E402
from database.db import db  # noqa: E402

failures = 0


def check(label, condition, detail=""):
    global failures
    if not condition:
        failures += 1
    print(f"{'PASS' if condition else 'FAIL'}  {label}{'' if condition else '   ' + str(detail)}")


def stamp(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def run_checks(client):
    def get(url, **params):
        return client.get(url, query_string=params)

    def post(url, payload):
        return client.post(url, json=payload)

    def code_of(response):
        return ((response.get_json() or {}).get("error") or {}).get("code")

    # ---- health and empty database ----
    r = get("/api/health")
    check("health is ok", r.status_code == 200 and r.get_json()["data"]["status"] == "ok")
    check("no sensors yet", get("/api/sensors").get_json()["data"] == [])
    r = get("/api/air-quality/current")
    check("current is an empty list on an empty DB", r.status_code == 200 and r.get_json()["data"] == [])
    r = get("/api/air-quality/history")
    check("history is empty on an empty DB",
          r.status_code == 200 and r.get_json()["data"] == [] and r.get_json()["meta"]["total"] == 0)
    stats = get("/api/ingestion/stats").get_json()["data"]
    check("stats are zero on an empty DB",
          stats["total_received"] == 0 and stats["rejected"] == 0 and stats["latest_ingestion_at"] is None)

    # ---- register sensors ----
    ids = ["SIM-API-1", "SIM-API-2", "SIM-API-3"]
    for sid in ids:
        check(f"register {sid}", post("/api/sensors", {"sensor_id": sid, "location": f"Check {sid}"}).status_code == 201)
    check("registering the same sensor twice gives 409",
          post("/api/sensors", {"sensor_id": ids[0], "location": "x"}).status_code == 409)
    post("/api/sensors", {"sensor_id": "SIM-API-EMPTY", "location": "Never sends data"})

    # ---- valid readings from three sensors ----
    base = datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None) - timedelta(seconds=600)
    sent = {sid: [] for sid in ids}

    def reading(sid, k, **changes):
        data = {
            "reading_id": str(uuid.uuid4()), "sensor_id": sid,
            "timestamp": stamp(base + timedelta(seconds=10 * k)),
            "pm25": 20.0 + k, "pm10": 35.0 + k, "co": 0.6, "no2": 22.0,
            "temperature": 28.0, "humidity": 55.0,
        }
        data.update(changes)
        return data

    for sid in ids:
        for k in range(5):
            payload = reading(sid, k)
            r = post("/api/sensor/data", payload)
            if r.status_code == 201 and r.get_json()["data"]["reading_id"] == payload["reading_id"]:
                sent[sid].append(payload)
    check("15 valid readings from 3 sensors stored (201)", all(len(v) == 5 for v in sent.values()))

    # ---- invalid readings must be rejected ----
    first = sent[ids[0]][0]
    cases = [
        ("missing field", {k: v for k, v in reading(ids[0], 20).items() if k != "co"}, 400, "VALIDATION_ERROR"),
        ("negative PM2.5", reading(ids[0], 21, pm25=-3.0), 400, "OUT_OF_RANGE"),
        ("unknown sensor", reading("NOPE", 22), 404, "SENSOR_NOT_FOUND"),
        ("duplicate reading_id", {**reading(ids[0], 23), "reading_id": first["reading_id"]}, 409, "DUPLICATE_READING"),
        ("duplicate timestamp", reading(ids[0], 24, timestamp=first["timestamp"]), 409, "DUPLICATE_TIMESTAMP"),
        ("invalid timestamp", reading(ids[0], 25, timestamp="not-a-date"), 400, "VALIDATION_ERROR"),
    ]
    for label, payload, status, code in cases:
        r = post("/api/sensor/data", payload)
        check(f"reject: {label}", r.status_code == status and code_of(r) == code, (r.status_code, code_of(r)))
    r = client.post("/api/sensor/data", data="this is not json", content_type="application/json")
    check("reject: body is not JSON", r.status_code == 400 and code_of(r) == "INVALID_JSON")

    # ---- current ----
    r = get("/api/air-quality/current")
    items = r.get_json()["data"]
    check("current: one reading per sensor with data", r.status_code == 200 and len(items) == 3, len(items))
    check("current: it is the newest reading of each sensor", all(
        any(i["sensor_id"] == sid and i["timestamp"] == sent[sid][-1]["timestamp"] for i in items) for sid in ids))
    check("current: sensors without data are not listed", all(i["sensor_id"] != "SIM-API-EMPTY" for i in items))
    r = get("/api/air-quality/current", sensor_id=ids[1])
    check("current: filter by sensor", len(r.get_json()["data"]) == 1 and r.get_json()["data"][0]["sensor_id"] == ids[1])
    check("current: unknown sensor gives 404", get("/api/air-quality/current", sensor_id="NOPE").status_code == 404)

    # ---- history ----
    body = get("/api/air-quality/history").get_json()
    check("history: all 15 readings", body["meta"]["total"] == 15 and len(body["data"]) == 15, body["meta"])
    stamps = [x["timestamp"] for x in body["data"]]
    check("history: newest first by default", stamps == sorted(stamps, reverse=True))

    body = get("/api/air-quality/history", sensor_id=ids[0], per_page=2, page=1).get_json()
    check("history: page 1 has 2 items, total 5, 3 pages",
          len(body["data"]) == 2 and body["meta"]["total"] == 5 and body["meta"]["pages"] == 3, body["meta"])
    check("history: last page has 1 item",
          len(get("/api/air-quality/history", sensor_id=ids[0], per_page=2, page=3).get_json()["data"]) == 1)
    r = get("/api/air-quality/history", sensor_id=ids[0], per_page=2, page=99)
    check("history: a page beyond the end is empty, not an error", r.status_code == 200 and r.get_json()["data"] == [])

    stamps = [x["timestamp"] for x in get("/api/air-quality/history", sensor_id=ids[0], order="asc").get_json()["data"]]
    check("history: order=asc gives oldest first", len(stamps) == 5 and stamps == sorted(stamps))

    window = get("/api/air-quality/history", sensor_id=ids[0],
                 start_time=sent[ids[0]][1]["timestamp"], end_time=sent[ids[0]][3]["timestamp"]).get_json()
    check("history: time window is inclusive (3 readings)", window["meta"]["total"] == 3, window["meta"])

    check("history: per_page=0 rejected", get("/api/air-quality/history", per_page=0).status_code == 400)
    check("history: start after end rejected", get(
        "/api/air-quality/history", start_time=stamp(base + timedelta(seconds=50)), end_time=stamp(base)).status_code == 400)
    check("history: invalid start_time rejected", get("/api/air-quality/history", start_time="yesterday").status_code == 400)
    check("history: unknown sensor gives 404", get("/api/air-quality/history", sensor_id="NOPE").status_code == 404)

    # ---- sensors ----
    rows = {s["sensor_id"]: s for s in get("/api/sensors").get_json()["data"]}
    check("sensors: 4 listed", len(rows) == 4, list(rows))
    check("sensors: reading counts", all(rows[s]["readings_count"] == 5 for s in ids))
    check("sensors: a sensor that just sent data is online (even with 10-minute-old timestamps)",
          all(rows[s]["connectivity"] == "online" for s in ids), [rows[s]["connectivity"] for s in ids])
    empty = rows["SIM-API-EMPTY"]
    check("sensors: a sensor with no data is no-data",
          empty["connectivity"] == "no-data" and empty["readings_count"] == 0 and empty["last_reading_at"] is None)

    # ---- stats ----
    stats = get("/api/ingestion/stats").get_json()["data"]
    check("stats: 15 stored, 7 rejected, 22 received",
          (stats["stored"], stats["rejected"], stats["total_received"]) == (15, 7, 22), stats)
    check("stats: 4 registered sensors", stats["registered_sensors"] == 4)
    expected = {"VALIDATION_ERROR": 2, "OUT_OF_RANGE": 1, "SENSOR_NOT_FOUND": 1,
                "DUPLICATE_READING": 1, "DUPLICATE_TIMESTAMP": 1, "INVALID_JSON": 1}
    check("stats: rejection reasons", stats["rejected_by_reason"] == expected, stats["rejected_by_reason"])
    check("stats: latest ingestion time present", stats["latest_ingestion_at"] is not None)

    r = get("/api/nope")
    check("unknown URL gives a JSON 404", r.status_code == 404 and r.get_json()["success"] is False)


def main() -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        uri = f"sqlite:///{(Path(tmp) / 'api_check.db').as_posix()}"
        app = create_app(type("CheckConfig", (Config,), {"SQLALCHEMY_DATABASE_URI": uri}))
        with app.app_context():
            db.create_all()
        run_checks(app.test_client())
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
    print()
    print("ALL CHECKS PASSED" if failures == 0 else f"{failures} CHECK(S) FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())