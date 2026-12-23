import os

import pandas as pd
import psycopg
from dotenv import load_dotenv

load_dotenv()

def get_connection():
    return psycopg.connect(
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD")
    )
    
    
def load_stations(cur, stations_df):
    query = """
        INSERT INTO warehouse.dim_station (
            location_id,
            station_name,
            locality,
            country,
            latitude,
            longitude,
            timezone,
            provider
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)

        ON CONFLICT (location_id)
        DO UPDATE SET
            station_name = EXCLUDED.station_name,
            locality = EXCLUDED.locality,
            country = EXCLUDED.country,
            latitude = EXCLUDED.latitude,
            longitude = EXCLUDED.longitude,
            timezone = EXCLUDED.timezone,
            provider = EXCLUDED.provider;
    """

    columns = [
        "location_id",
        "station_name",
        "locality",
        "country",
        "latitude",
        "longitude",
        "timezone",
        "provider"
    ]

    records = list(
        stations_df[columns].itertuples(index=False, name=None)
    )

    cur.executemany(query, records)
    print(f"Processed {len(records)} stations")


def load_sensors(cur, sensors_df):
    query = """
            INSERT INTO warehouse.dim_sensor (
                sensor_id,
                location_id,
                parameter,
                unit
            )
            VALUES (%s, %s, %s, %s)
    
            ON CONFLICT (sensor_id)
            DO UPDATE SET
                location_id = EXCLUDED.location_id,
                parameter = EXCLUDED.parameter,
                unit = EXCLUDED.unit
        """
        
    columns = [
        "sensor_id",
        "location_id",
        "parameter",
        "unit"
    ]
    
    records = list(
        sensors_df[columns].itertuples(index=False, name=None)
    )
    
    cur.executemany(query, records)
    print(f"Processed {len(records)} sensors")
 
        
def load_measurements(cur, measurements_df):
    query = """
        INSERT INTO warehouse.fact_air_quality (
            sensor_id,
            period_start_utc,
            period_end_utc,
            value,
            reporting_interval,
            observed_interval,
            has_flags
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s)

        ON CONFLICT (
            sensor_id,
            period_start_utc,
            period_end_utc
        )
        DO UPDATE SET
            value = EXCLUDED.value,
            reporting_interval = EXCLUDED.reporting_interval,
            observed_interval = EXCLUDED.observed_interval,
            has_flags = EXCLUDED.has_flags;
    """

    records = []

    for row in measurements_df.itertuples(index=False):
        record = (
            int(row.sensor_id),
            row.period_start_utc.to_pydatetime(),
            row.period_end_utc.to_pydatetime(),
            float(row.value),
            row.interval.to_pytimedelta(),
            (
                row.observed_interval.to_pytimedelta()
                if pd.notna(row.observed_interval)
                else None
            ),
            bool(row.has_flags)
        )

        records.append(record)

    cur.executemany(query, records)

    print(f"Processed {len(records)} measurements")  
        
if __name__ == "__main__":
    from transform import (
        transform_locations,
        transform_all_measurements,
        convert_data_types,
        validate_measurements,
        validate_relationships
    )

    # Transform data
    stations_df, sensors_df = transform_locations("data/raw/openaq/locations")

    measurements_df = transform_all_measurements("data/raw/openaq/measurements")

    measurements_df = convert_data_types(measurements_df)

    # Validate data
    measurement_report = validate_measurements(measurements_df)

    relationship_report = validate_relationships(
        stations_df,
        sensors_df,
        measurements_df
    )

    report = {**measurement_report, **relationship_report}

    for check, count in report.items():
        print(f"{check}: {count}")

    # Stop loading if validation fails
    errors = {
        key: value
        for key, value in report.items()
        if key not in ("total_records", "flagged_records")
        and value > 0
    }

    if errors:
        raise ValueError(f"Data validation failed: {errors}")

    # Load data within a single transaction
    with get_connection() as conn:
        with conn.cursor() as cur:
            load_stations(cur, stations_df)
            load_sensors(cur, sensors_df)
            load_measurements(cur, measurements_df)

    print("Database transaction committed successfully.")