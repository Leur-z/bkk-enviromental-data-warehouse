"""Run against bkk_edw_test after applying the warehouse schema."""

import os

import pandas as pd
import psycopg
import pytest
from dotenv import load_dotenv

from src.load import load_stations, load_sensors, load_measurements

load_dotenv()


@pytest.fixture
def cur():
    dbname = os.getenv("TEST_DB_NAME")
    if not dbname:
        pytest.skip("Set TEST_DB_NAME=bkk_edw_test to run PostgreSQL tests")
    if dbname != "bkk_edw_test":
        pytest.fail("These tests only run on bkk_edw_test")

    with psycopg.connect(
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
        dbname=dbname,
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        connect_timeout=5,
        autocommit=True,
    ) as conn:
        # Roll back all test rows, even when a test passes.
        with conn.transaction(force_rollback=True):
            with conn.cursor() as cursor:
                cursor.execute("SELECT current_database()")
                if cursor.fetchone()[0] != "bkk_edw_test":
                    pytest.fail("Unexpected database")
                yield cursor


@pytest.fixture
def stations():
    return pd.DataFrame([{
        "location_id": 900001,
        "station_name": "Test Station",
        "locality": "Bangkok",
        "country": "Thailand",
        "latitude": 13.76,
        "longitude": 100.56,
        "timezone": "Asia/Bangkok",
        "provider": "Air4Thai",
    }])


@pytest.fixture
def sensors():
    return pd.DataFrame([{
        "sensor_id": 900002,
        "location_id": 900001,
        "parameter": "pm25",
        "unit": "µg/m³",
    }])


@pytest.fixture
def measurements():
    return pd.DataFrame([{
        "sensor_id": 900002,
        "period_start_utc": pd.Timestamp("2026-12-20T00:00:00Z"),
        "period_end_utc": pd.Timestamp("2026-12-20T01:00:00Z"),
        "value": 25.5,
        "interval": pd.Timedelta(hours=1),
        "observed_interval": pd.NaT,
        "has_flags": False,
    }])


@pytest.fixture
def loaded_sensor(cur, stations, sensors):
    load_stations(cur, stations)
    load_sensors(cur, sensors)


def test_load_stations(cur, stations):
    load_stations(cur, stations)
    cur.execute("""
        SELECT station_name, timezone
        FROM warehouse.dim_station
        WHERE location_id = 900001
    """)
    assert cur.fetchone() == ("Test Station", "Asia/Bangkok")


def test_load_sensors(cur, loaded_sensor):
    cur.execute("""
        SELECT location_id, parameter, unit
        FROM warehouse.dim_sensor
        WHERE sensor_id = 900002
    """)
    assert cur.fetchone() == (900001, "pm25", "µg/m³")


def test_load_measurements(cur, loaded_sensor, measurements):
    load_measurements(cur, measurements)
    cur.execute("""
        SELECT value, reporting_interval, observed_interval, has_flags
        FROM warehouse.fact_air_quality
        WHERE sensor_id = 900002
    """)
    assert cur.fetchall() == [(25.5, pd.Timedelta(hours=1), None, False)]


def test_repeated_load(cur, loaded_sensor, measurements):
    load_measurements(cur, measurements)
    load_measurements(cur, measurements)

    cur.execute("""
        SELECT COUNT(*) FROM warehouse.fact_air_quality
        WHERE sensor_id = 900002
    """)
    assert cur.fetchone()[0] == 1


def test_measurement_upsert(cur, loaded_sensor, measurements):
    load_measurements(cur, measurements)
    measurements.loc[0, "value"] = 31.5
    load_measurements(cur, measurements)

    cur.execute("""
        SELECT value FROM warehouse.fact_air_quality
        WHERE sensor_id = 900002
    """)
    assert cur.fetchall() == [(31.5,)]


def test_unknown_sensor(cur, measurements):
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with cur.connection.transaction():
            load_measurements(cur, measurements)


def test_failed_batch_rolls_back(cur, stations, sensors, measurements):
    # A failed measurement should undo both earlier inserts.
    measurements.loc[0, "sensor_id"] = 900003
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with cur.connection.transaction():
            load_stations(cur, stations)
            load_sensors(cur, sensors)
            load_measurements(cur, measurements)

    cur.execute("SELECT 1 FROM warehouse.dim_station WHERE location_id = 900001")
    assert cur.fetchone() is None
    cur.execute("SELECT 1 FROM warehouse.dim_sensor WHERE sensor_id = 900002")
    assert cur.fetchone() is None
