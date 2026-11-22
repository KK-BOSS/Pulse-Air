"""Tests for GET /api/air-quality/history (filters, window, pagination) and /current."""
import pytest

HISTORY = "/api/air-quality/history"
CURRENT = "/api/air-quality/current"
INGEST = "/api/sensor/data"


# ---------------------------------------------------------------- 8. history
def test_history_is_empty_on_a_new_database(client):
    response = client.get(HISTORY)
    assert response.status_code == 200
    assert response.get_json()["data"] == []
    assert response.get_json()["meta"]["total"] == 0


def test_history_returns_every_reading_newest_first(client, loaded):
    body = client.get(HISTORY).get_json()
    assert body["meta"]["total"] == 15
    assert len(body["data"]) == 15
    stamps = [r["timestamp"] for r in body["data"]]
    assert stamps == sorted(stamps, reverse=True)


def test_history_can_be_filtered_by_sensor(client, loaded):
    body = client.get(HISTORY, query_string={"sensor_id": "SIM-T2"}).get_json()
    assert body["meta"]["total"] == 5
    assert {r["sensor_id"] for r in body["data"]} == {"SIM-T2"}


def test_history_returns_the_raw_values_that_were_sent(client, loaded):
    sent = {p["reading_id"]: p for payloads in loaded.values() for p in payloads}
    rows = client.get(HISTORY, query_string={"per_page": 100}).get_json()["data"]
    assert len(rows) == 15
    for row in rows:
        for field, value in sent[row["reading_id"]].items():
            assert row[field] == value


def test_order_ascending_returns_oldest_first(client, loaded):
    rows = client.get(HISTORY, query_string={"sensor_id": "SIM-T1", "order": "asc"}).get_json()["data"]
    assert [r["reading_id"] for r in rows] == [p["reading_id"] for p in loaded["SIM-T1"]]


def test_time_window_is_inclusive_at_both_ends(client, loaded):
    sent = loaded["SIM-T1"]
    body = client.get(HISTORY, query_string={
        "sensor_id": "SIM-T1", "order": "asc",
        "start_time": sent[1]["timestamp"], "end_time": sent[3]["timestamp"],
    }).get_json()
    assert [r["reading_id"] for r in body["data"]] == [p["reading_id"] for p in sent[1:4]]


def test_start_time_only_and_end_time_only(client, loaded):
    sent = loaded["SIM-T3"]
    after = client.get(HISTORY, query_string={"sensor_id": "SIM-T3", "start_time": sent[3]["timestamp"]})
    before = client.get(HISTORY, query_string={"sensor_id": "SIM-T3", "end_time": sent[0]["timestamp"]})
    assert after.get_json()["meta"]["total"] == 2
    assert before.get_json()["meta"]["total"] == 1


def test_history_of_an_unknown_sensor_is_404(client, code_of):
    response = client.get(HISTORY, query_string={"sensor_id": "NOPE"})
    assert response.status_code == 404
    assert code_of(response) == "SENSOR_NOT_FOUND"


@pytest.mark.parametrize("params", [
    {"per_page": "0"}, {"per_page": "501"}, {"page": "0"}, {"page": "abc"},
    {"order": "sideways"}, {"start_time": "yesterday"}, {"sensor_id": "bad id!"},
], ids=["per_page-zero", "per_page-too-big", "page-zero", "page-text",
        "bad-order", "bad-start_time", "bad-sensor_id"])
def test_invalid_query_parameters_are_rejected(client, code_of, params):
    response = client.get(HISTORY, query_string=params)
    assert response.status_code == 400
    assert code_of(response) == "VALIDATION_ERROR"


def test_start_after_end_is_rejected(client, ts, code_of):
    response = client.get(HISTORY, query_string={"start_time": ts(50), "end_time": ts(10)})
    assert response.status_code == 400
    assert code_of(response) == "VALIDATION_ERROR"


# ---------------------------------------------------------------- 9. pagination
def test_pagination_pages_and_meta(client, loaded):
    first = client.get(HISTORY, query_string={"sensor_id": "SIM-T1", "per_page": 2, "page": 1}).get_json()
    assert len(first["data"]) == 2
    assert first["meta"]["page"] == 1
    assert first["meta"]["per_page"] == 2
    assert first["meta"]["total"] == 5
    assert first["meta"]["pages"] == 3

    last = client.get(HISTORY, query_string={"sensor_id": "SIM-T1", "per_page": 2, "page": 3}).get_json()
    assert len(last["data"]) == 1


def test_all_pages_together_equal_the_full_history(client, loaded):
    collected = []
    for page in range(1, 5):   # 15 readings at 4 per page = 4 pages
        rows = client.get(HISTORY, query_string={"per_page": 4, "page": page}).get_json()["data"]
        collected.extend(r["reading_id"] for r in rows)

    everything = client.get(HISTORY, query_string={"per_page": 100}).get_json()["data"]
    assert collected == [r["reading_id"] for r in everything]
    assert len(set(collected)) == 15   # no reading appears twice, none is missing


def test_a_page_beyond_the_end_is_empty_not_an_error(client, loaded):
    response = client.get(HISTORY, query_string={"per_page": 4, "page": 99})
    assert response.status_code == 200
    assert response.get_json()["data"] == []


# ---------------------------------------------------------------- current
def test_current_returns_the_newest_reading_of_each_sensor(client, loaded):
    data = client.get(CURRENT).get_json()["data"]
    assert len(data) == 3
    by_sensor = {r["sensor_id"]: r for r in data}
    for sensor_id, payloads in loaded.items():
        assert by_sensor[sensor_id]["reading_id"] == payloads[-1]["reading_id"]


def test_current_is_empty_on_a_new_database(client):
    response = client.get(CURRENT)
    assert response.status_code == 200
    assert response.get_json()["data"] == []


def test_current_can_be_filtered_by_sensor(client, loaded):
    data = client.get(CURRENT, query_string={"sensor_id": "SIM-T2"}).get_json()["data"]
    assert [r["sensor_id"] for r in data] == ["SIM-T2"]


def test_current_for_an_unknown_sensor_is_404(client, code_of):
    response = client.get(CURRENT, query_string={"sensor_id": "NOPE"})
    assert response.status_code == 404
    assert code_of(response) == "SENSOR_NOT_FOUND"


def test_sensors_without_readings_are_not_listed(client, sensors, make_reading):
    client.post(INGEST, json=make_reading("SIM-T1"))
    data = client.get(CURRENT).get_json()["data"]
    assert [r["sensor_id"] for r in data] == ["SIM-T1"]