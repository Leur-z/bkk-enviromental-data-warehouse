import logging
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from datetime import date

from extract import load_locations, backfill_all_locations

from transform import (
    transform_locations,
    transform_all_measurements,
    convert_data_types,
    validate_measurements,
    validate_relationships
)

from load import (
    get_connection,
    load_stations,
    load_sensors,
    load_measurements
)

def setup_logging():
    Path("logs").mkdir(exist_ok=True)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[
            logging.FileHandler("logs/pipeline.log", encoding="utf-8"),
            logging.StreamHandler()
        ]
    )
    
def run_pipeline(start_date, end_date):
    logging.info("ETL pipeline started")

    # Extract
    logging.info("Starting extraction")
    locations = load_locations("config/locations.json")
    backfill_all_locations(locations, start_date, end_date)
    logging.info("Extraction stage finished")

    # Transform
    logging.info("Starting transformation")
    location_ids = {
        location["location_id"] for location in locations
    }
    stations_df, sensors_df = transform_locations("data/raw/openaq/locations", location_ids)
    
    if sensors_df.empty:
        raise ValueError("No PM2.5 sensors found for the configured stations")

    sensor_ids = set(sensors_df["sensor_id"])
    
    measurements_df = transform_all_measurements("data/raw/openaq/measurements", start_date, end_date, sensor_ids)
    measurements_df = convert_data_types(measurements_df)

    logging.info("Stations: %d", len(stations_df))
    logging.info("Sensors: %d", len(sensors_df))
    logging.info("Measurements: %d", len(measurements_df))
    
    # Validate
    logging.info("Starting data quality validation")
    measurement_report = validate_measurements(measurements_df)
    relationship_report = validate_relationships(
        stations_df,
        sensors_df,
        measurements_df
    )
    
    report = {**measurement_report, **relationship_report}
    for check, count in report.items():
        logging.info("%s: %s", check, count)
    errors = {
        key: value
        for key, value in report.items()
        if key not in ("total_records", "flagged_records")
        and value > 0
    }
    if errors:
        raise ValueError(f"Data validation failed: {errors}")

    logging.info("Data validation passed")

    # Load
    logging.info("Starting database loading")

    with get_connection() as conn:
        with conn.cursor() as cur:
            load_stations(cur, stations_df)
            load_sensors(cur, sensors_df)
            load_measurements(cur, measurements_df)

    logging.info("Database transaction committed")
    logging.info("ETL pipeline completed")
    
if __name__ == "__main__":
    setup_logging()

    end_date = datetime.now(ZoneInfo("Asia/Bangkok")).date()
    start_date = end_date - timedelta(days=7)

    try:
        run_pipeline(start_date, end_date)

    except Exception:
        logging.exception("ETL pipeline failed")
        raise