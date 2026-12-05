from datetime import datetime, timedelta

from database.db import db
from models import AirQualityReading, AQIRecord, ProcessedReading, Sensor

T0 = datetime(2026, 1, 1, 0, 0, 0)
STEADY = dict(pm25=45.0, pm10=120.0, co=1.5, no2=30.0)


def seed(sensor_id="S1", hours=20, per_hour=12, start=T0, values=None, location=None):
    values = values or STEADY
    if not Sensor.query.filter_by(sensor_id=sensor_id).first():
        db.session.add(Sensor(sensor_id=sensor_id, location=location or f"{sensor_id} site"))
        db.session.flush()
    for i in range(hours * per_hour):
        ts = start + timedelta(seconds=i * (3600 // per_hour))
        raw = AirQualityReading(reading_id=f"{sensor_id}-{start:%d%H}-{i}", sensor_id=sensor_id,
                                timestamp=ts, pm25=1, pm10=1, co=1, no2=1, temperature=1, humidity=1)
        db.session.add(raw)
        db.session.flush()
        db.session.add(ProcessedReading(
            raw_reading_id=raw.id, reading_id=raw.reading_id, sensor_id=sensor_id, timestamp=ts,
            filtered_pm25=values["pm25"], filtered_pm10=values["pm10"],
            filtered_co=values["co"], filtered_no2=values["no2"], quality_status="good"))
    db.session.commit()


def get(client, url):
    response = client.get(url)
    return response, response.get_json()


# ---------- calculate ----------

def test_calculate_creates_records_and_a_second_call_creates_none(app, client):
    with app.app_context():
        seed(hours=20)
    r = client.post("/api/aqi/calculate", json={})
    body = r.get_json()
    assert r.status_code == 200 and body["success"] is True
    assert body["data"]["calculated"] == 240 and body["data"]["remaining"] == 0
    again = client.post("/api/aqi/calculate").get_json()
    assert again["data"]["calculated"] == 0
    with app.app_context():
        assert AQIRecord.query.count() == 240


def test_calculate_validates_input(app, client):
    assert client.post("/api/aqi/calculate", json={"batch_size": 0}).status_code == 400
    assert client.post("/api/aqi/calculate", json={"batch_size": "x"}).status_code == 400
    assert client.post("/api/aqi/calculate", json={"batch_size": True}).status_code == 400
    assert client.post("/api/aqi/calculate", json={"batch_size": 6000}).status_code == 400
    assert client.post("/api/aqi/calculate", json=[1]).status_code == 400
    assert client.post("/api/aqi/calculate", json={"sensor_id": "NOPE"}).status_code == 404


def test_calculate_for_one_sensor(app, client):
    with app.app_context():
        seed("S1", hours=2)
        seed("S2", hours=2)
    body = client.post("/api/aqi/calculate", json={"sensor_id": "S1"}).get_json()["data"]
    assert body["sensors"] == {"S1": 24} and body["remaining"] == 0
    with app.app_context():
        assert AQIRecord.query.filter_by(sensor_id="S2").count() == 0


# ---------- current ----------

def test_current_is_empty_before_any_calculation(app, client):
    r, body = get(client, "/api/aqi/current")
    assert r.status_code == 200 and body["data"] == []


def test_current_returns_the_newest_record_per_sensor_with_location_and_advisory(app, client):
    with app.app_context():
        seed("S1", hours=20, location="Lab A")
        seed("S2", hours=3, location="Lab B")
    client.post("/api/aqi/calculate")
    r, body = get(client, "/api/aqi/current")
    rows = {x["sensor_id"]: x for x in body["data"]}
    assert set(rows) == {"S1", "S2"}
    assert rows["S1"]["calculation_status"] == "valid" and rows["S1"]["overall_aqi"] == 114
    assert rows["S1"]["aqi_category"] == "Moderate" and rows["S1"]["location"] == "Lab A"
    assert rows["S1"]["color"] and "breathing discomfort" in rows["S1"]["advisory"]
    assert rows["S2"]["calculation_status"] == "insufficient_data"
    assert rows["S2"]["overall_aqi"] is None and rows["S2"]["advisory"] is None
    assert get(client, "/api/aqi/current?sensor_id=S2")[1]["data"][0]["sensor_id"] == "S2"
    assert get(client, "/api/aqi/current?sensor_id=NOPE")[0].status_code == 404


# ---------- history ----------

def test_history_pagination_order_and_filters(app, client):
    with app.app_context():
        seed("S1", hours=20)
    client.post("/api/aqi/calculate")
    r, body = get(client, "/api/aqi/history?sensor_id=S1&per_page=5&order=asc")
    assert r.status_code == 200 and len(body["data"]) == 5
    assert body["meta"]["total"] == 240 and body["meta"]["pages"] == 48
    ts = [x["timestamp"] for x in body["data"]]
    assert ts == sorted(ts)
    newest = get(client, "/api/aqi/history?per_page=1&order=desc")[1]["data"][0]
    assert newest["timestamp"] > ts[-1]
    window = get(client, "/api/aqi/history?start_time=2026-01-01T10:00:00Z&end_time=2026-01-01T10:59:59Z&per_page=500")[1]
    assert window["meta"]["total"] == 12
    valid = get(client, "/api/aqi/history?status=valid&per_page=500")[1]
    assert 0 < valid["meta"]["total"] < 240
    assert all(x["calculation_status"] == "valid" for x in valid["data"])


def test_history_rejects_bad_parameters(app, client):
    assert client.get("/api/aqi/history?status=maybe").status_code == 400
    assert client.get("/api/aqi/history?resolution=weekly").status_code == 400
    assert client.get("/api/aqi/history?per_page=0").status_code == 400
    assert client.get("/api/aqi/history?sensor_id=NOPE").status_code == 404


def test_hourly_history_is_the_last_valid_aqi_of_each_hour(app, client):
    with app.app_context():
        seed("S1", hours=20)
    client.post("/api/aqi/calculate")
    r, body = get(client, "/api/aqi/history?sensor_id=S1&resolution=hourly&order=asc&per_page=100")
    items = body["data"]
    assert body["meta"]["resolution"] == "hourly"
    assert len(items) == 5                                  # valid only from hour 15 to hour 19
    assert [x["bucket_start"] for x in items][0] == "2026-01-01T15:00:00Z"
    assert all(x["overall_aqi"] == 114 for x in items)


def test_daily_history_has_one_point_per_day(app, client):
    with app.app_context():
        seed("S1", hours=20)
        seed("S1", hours=10, start=T0 + timedelta(hours=20))   # crosses into 2 Jan
    client.post("/api/aqi/calculate")
    items = get(client, "/api/aqi/history?sensor_id=S1&resolution=daily&order=asc")[1]["data"]
    assert [x["bucket_start"] for x in items] == ["2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z"]


# ---------- details ----------

def test_details_explain_the_calculation(app, client):
    with app.app_context():
        seed("S1", hours=20)
    client.post("/api/aqi/calculate")
    r, body = get(client, "/api/aqi/details/S1")
    data = body["data"]
    assert r.status_code == 200 and data["record"]["overall_aqi"] == 114
    pm25 = data["pollutants"]["pm25"]
    assert pm25["sub_index"] == 75 and pm25["hours_of_data"] == 20
    assert pm25["window_hours"] == 24 and pm25["min_hours"] == 16 and pm25["label"] == "PM2.5"
    assert data["pollutants"]["co"]["window_hours"] == 8
    assert data["not_measured"] == ["so2", "o3", "nh3", "pb"]
    assert any("only" in n for n in data["notes"])
    assert data["table_verified"] is False


def test_details_for_an_insufficient_record_say_why(app, client):
    with app.app_context():
        seed("S1", hours=3)
    client.post("/api/aqi/calculate")
    data = get(client, "/api/aqi/details/S1")[1]["data"]
    assert data["record"]["overall_aqi"] is None
    assert data["pollutants"]["pm25"]["status"] == "insufficient_coverage"
    assert "3 of the 16" in data["pollutants"]["pm25"]["excluded_reason"]
    assert data["reasons"]


def test_details_errors(app, client):
    assert client.get("/api/aqi/details/NOPE").status_code == 404
    with app.app_context():
        seed("S1", hours=1)
    assert client.get("/api/aqi/details/S1").status_code == 404       # known sensor, nothing calculated


# ---------- categories ----------

def test_categories_lists_all_six_with_ranges_and_advisories(app, client):
    r, body = get(client, "/api/aqi/categories")
    cats = body["data"]["categories"]
    assert r.status_code == 200 and len(cats) == 6
    assert [c["name"] for c in cats][0] == "Good" and cats[-1]["aqi_high"] == 500
    assert all(c["advisory"] and c["color"] for c in cats)
    assert body["data"]["verified"] is False


# ---------- stats ----------

def test_stats_summarise_valid_records(app, client):
    with app.app_context():
        seed("S1", hours=20)
    client.post("/api/aqi/calculate")
    data = get(client, "/api/aqi/stats?sensor_id=S1")[1]["data"]
    assert data["records"] == 240 and data["valid_records"] + data["insufficient_records"] == 240
    assert data["current_aqi"] == 114 and data["current_category"] == "Moderate"
    assert data["highest_aqi"] == data["lowest_aqi"] == 114 and data["average_aqi"] == 114.0
    assert data["dominant_pollutant"] == "pm10"
    assert data["latest_record_time"] and data["latest_calculation_time"]


def test_stats_before_any_calculation_are_empty_not_zero(app, client):
    data = get(client, "/api/aqi/stats")[1]["data"]
    assert data["records"] == 0 and data["current_aqi"] is None
    assert data["highest_aqi"] is None and data["average_aqi"] is None
    assert data["dominant_pollutant"] is None and data["latest_calculation_time"] is None


def test_stats_with_only_insufficient_records_have_no_aqi_numbers(app, client):
    with app.app_context():
        seed("S1", hours=3)
    client.post("/api/aqi/calculate")
    data = get(client, "/api/aqi/stats?sensor_id=S1")[1]["data"]
    assert data["records"] == 36 and data["valid_records"] == 0
    assert data["current_status"] == "insufficient_data" and data["current_aqi"] is None
    assert data["highest_aqi"] is None and data["average_aqi"] is None


def test_stats_across_sensors_and_unknown_sensor(app, client):
    with app.app_context():
        seed("S1", hours=20)
        seed("S2", hours=20, values=dict(pm25=250.0, pm10=400.0, co=1.5, no2=30.0))
    client.post("/api/aqi/calculate")
    allv = get(client, "/api/aqi/stats")[1]["data"]
    assert allv["highest_aqi"] > 300 and allv["lowest_aqi"] == 114
    assert get(client, "/api/aqi/stats?sensor_id=NOPE")[0].status_code == 404
