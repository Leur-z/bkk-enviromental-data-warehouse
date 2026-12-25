import json

import pandas as pd
import pytest

from src.transform import (
    transform_measurements,
    convert_data_types,
    validate_measurements,
    validate_relationships,
)


def test_transform_measurements(tmp_path):
    data = {
        "results": [
            {
                "value": 25.5,
                "parameter": {"name": "pm25", "units": "µg/m³"},
                "period": {
                    "datetimeFrom": {"utc": "2026-12-20T00:00:00Z"},
                    "datetimeTo": {"utc": "2026-12-20T01:00:00Z"},
                    "interval": "01:00:00",
                },
                "coverage": {"observedInterval": "24:00:00"},
                "flagInfo": {"hasFlags": False},
            }
        ]
    }

    file_path = tmp_path / "1304357" / "2026-12-20.json"
    file_path.parent.mkdir()

    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f)

    df = transform_measurements(file_path)

    assert isinstance(df, pd.DataFrame)
    assert df.shape == (1, 9)
    assert df.iloc[0].to_dict() == {
        "sensor_id": 1304357,
        "parameter": "pm25",
        "value": 25.5,
        "unit": "µg/m³",
        "period_start_utc": "2026-12-20T00:00:00Z",
        "period_end_utc": "2026-12-20T01:00:00Z",
        "interval": "01:00:00",
        "observed_interval": "24:00:00",
        "has_flags": False,
    }


def test_convert_data_types():
    df = pd.DataFrame({
        "period_start_utc": ["2026-12-20T00:00:00Z"],
        "period_end_utc": ["2026-12-20T01:00:00Z"],
        "interval": ["01:00:00"],
        "observed_interval": ["24:00:00"],
    })

    result = convert_data_types(df)

    assert result.loc[0, "period_start_utc"] == pd.Timestamp("2026-12-20T00:00:00Z")
    assert result.loc[0, "period_end_utc"] == pd.Timestamp("2026-12-20T01:00:00Z")
    assert result.loc[0, "interval"] == pd.Timedelta(hours=1)
    assert result.loc[0, "observed_interval"] == pd.Timedelta(hours=24)


def test_invalid_time_values():
    df = pd.DataFrame({
        "period_start_utc": ["invalid"],
        "period_end_utc": ["invalid"],
        "interval": ["invalid"],
        "observed_interval": ["invalid"],
    })

    result = convert_data_types(df)

    assert result.isna().all().all()


@pytest.fixture
def measurements_df():
    return pd.DataFrame({
        "sensor_id": [1304357],
        "parameter": ["pm25"],
        "value": [25.5],
        "unit": ["µg/m³"],
        "period_start_utc": [pd.Timestamp("2026-12-20T00:00:00Z")],
        "period_end_utc": [pd.Timestamp("2026-12-20T01:00:00Z")],
        "interval": [pd.Timedelta(hours=1)],
        "observed_interval": [pd.Timedelta(hours=24)],
        "has_flags": [False],
    })


def test_valid_measurements(measurements_df):
    report = validate_measurements(measurements_df)

    assert report == {
        "total_records": 1,
        "missing_required_values": 0,
        "duplicate_records": 0,
        "negative_values": 0,
        "invalid_timestamps": 0,
        "inconsistent_intervals": 0,
        "invalid_parameters": 0,
        "invalid_units": 0,
        "flagged_records": 0,
    }


@pytest.mark.parametrize("column, value, check", [
    ("value", None, "missing_required_values"),
    ("value", -1.5, "negative_values"),
    ("period_end_utc", pd.Timestamp("2026-12-20T00:00:00Z"), "invalid_timestamps"),
    ("interval", pd.Timedelta(hours=2), "inconsistent_intervals"),
    ("parameter", "pm10", "invalid_parameters"),
    ("unit", "mg/m³", "invalid_units"),
    ("has_flags", True, "flagged_records"),
])
def test_measurement_checks(measurements_df, column, value, check):
    measurements_df.loc[0, column] = value

    report = validate_measurements(measurements_df)

    assert report[check] == 1


def test_duplicate_measurements(measurements_df):
    df = pd.concat([measurements_df, measurements_df], ignore_index=True)
    # Same sensor and time period, different reading.
    df.loc[1, "value"] = 28.0

    report = validate_measurements(df)

    assert report["total_records"] == 2
    assert report["duplicate_records"] == 1


def test_valid_relationships(measurements_df):
    stations_df = pd.DataFrame({"location_id": [225641]})
    sensors_df = pd.DataFrame({"sensor_id": [1304357], "location_id": [225641]})

    report = validate_relationships(stations_df, sensors_df, measurements_df)

    assert report == {"unmatched_stations": 0, "unmatched_sensors": 0}


def test_unmatched_relationships(measurements_df):
    stations_df = pd.DataFrame({"location_id": [225641]})
    sensors_df = pd.DataFrame({"sensor_id": [101, 102], "location_id": [999, 998]})

    report = validate_relationships(stations_df, sensors_df, measurements_df)

    assert report["unmatched_stations"] == 2
    assert report["unmatched_sensors"] == 1
