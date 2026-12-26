import json
from pathlib import Path

import pandas as pd
from datetime import date

def transform_measurements(file_path):
    file_path = Path(file_path)
    sensor_id = int(file_path.parent.name)
    
    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    measurements = data["results"]
    rows = []

    for measurement in measurements:
        result = {
            "sensor_id": sensor_id,
            "parameter": measurement["parameter"]["name"],
            "value": measurement["value"],
            "unit": measurement["parameter"]["units"],
            "period_start_utc": measurement["period"]["datetimeFrom"]["utc"],
            "period_end_utc": measurement["period"]["datetimeTo"]["utc"],
            "interval": measurement["period"]["interval"],
            "observed_interval": (measurement.get("coverage") or {}).get("observedInterval"),
            "has_flags": measurement["flagInfo"]["hasFlags"],
        }
        rows.append(result)

    return pd.DataFrame(rows)
    
def transform_all_measurements(base_path, start_date, end_date, sensor_ids):
    base_path = Path(base_path)
    dataframes = []
    
    for sensor_id in sensor_ids:
        sensor_path = base_path / str(sensor_id)

        for file_path in sensor_path.glob("*.json"):
            file_date = date.fromisoformat(file_path.stem)
            
            if not start_date <= file_date < end_date:
                continue
            
            df = transform_measurements(file_path)
            dataframes.append(df)
        
    if not dataframes:
        raise ValueError(f"No measurement file found between {start_date} and {end_date}")
    
    return pd.concat(dataframes, ignore_index=True)

def convert_data_types(df):
    df = df.copy()

    # Convert timestamp columns
    df["period_start_utc"] = pd.to_datetime(df["period_start_utc"], utc=True, errors="coerce")
    df["period_end_utc"] = pd.to_datetime(df["period_end_utc"], utc=True, errors="coerce")
    # Convert interval columns
    df["interval"] = pd.to_timedelta(df["interval"], errors="coerce")
    df["observed_interval"] = pd.to_timedelta(df["observed_interval"], errors="coerce")
    
    return df

def validate_measurements(df):
    required_columns = [
        "sensor_id",
        "parameter",
        "value",
        "unit",
        "period_start_utc",
        "period_end_utc",
        "interval",
        "has_flags"
    ]
    duration = df["period_end_utc"] - df["period_start_utc"]
    
    report = {
        "total_records": df.shape[0],
        "missing_required_values": df[required_columns].isna().sum().sum(),
        "duplicate_records": df.duplicated(subset=["sensor_id", "period_start_utc", "period_end_utc"]).sum(),
        "negative_values": (df["value"] < 0).sum(),
        "invalid_timestamps": (df["period_end_utc"] <= df["period_start_utc"]).sum(),
        "inconsistent_intervals": (duration != df["interval"]).sum(),
        "invalid_parameters": (df["parameter"] != "pm25").sum(),
        "invalid_units": (df["unit"] != "µg/m³").sum(),
        "flagged_records": (df["has_flags"]).sum()
    }

    return report

def transform_locations(base_path, location_ids):
    base_path = Path(base_path)

    stations = []
    sensors = []

    for location_id in location_ids:
        file_path = base_path / f"{location_id}.json"
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        if not data["results"]:
            continue

        result = data["results"][0]

        station_info = {
            "location_id": result["id"],
            "station_name": result["name"],
            "locality": result["locality"],
            "country": result["country"]["name"],
            "latitude": result["coordinates"]["latitude"],
            "longitude": result["coordinates"]["longitude"],
            "timezone": result["timezone"],
            "provider": result["provider"]["name"]
        }

        stations.append(station_info)

        for sensor in result["sensors"]:
            if sensor["parameter"]["name"] == "pm25":
                sensor_info = {
                    "sensor_id": sensor["id"],
                    "location_id": result["id"],
                    "parameter": sensor["parameter"]["name"],
                    "unit": sensor["parameter"]["units"]
                }

                sensors.append(sensor_info)

    return pd.DataFrame(stations), pd.DataFrame(sensors)

def validate_relationships(stations_df, sensors_df, measurements_df):
    report = {
        "unmatched_stations": (
            ~sensors_df["location_id"].isin(stations_df["location_id"])
        ).sum(),

        "unmatched_sensors": (
            ~measurements_df["sensor_id"].isin(sensors_df["sensor_id"])
        ).sum()
    }

    return report
