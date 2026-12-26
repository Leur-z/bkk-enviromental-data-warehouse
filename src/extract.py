import os
import json
import logging
from pathlib import Path
from datetime import timedelta

import requests
from dotenv import load_dotenv


load_dotenv()

API_KEY = os.getenv("OPENAQ_API_KEY")
BASE_URL = "https://api.openaq.org/v3"

HEADERS = {
    "X-API-KEY": API_KEY
}

def fetch_data(endpoint, params=None):
    if not API_KEY:
        raise ValueError("OPENAQ_API_KEY is missing")
    
    res = requests.get(
        f"{BASE_URL}/{endpoint}",
        headers=HEADERS,
        params=params,
        timeout=30
    )

    res.raise_for_status()
    return res.json()

# retrieve station info
def get_location(location_id):
    return fetch_data(f"locations/{location_id}")

# retrieve sensor info
def get_sensor_ids(location_data, parameter):
    if not location_data["results"]:
        return []

    sensors = location_data["results"][0]["sensors"]
    sensor_ids = []
    
    for sensor in sensors:
        if sensor["parameter"]["name"] == parameter:
            sensor_ids.append(sensor["id"])
            
    return sensor_ids

# retrieve historical measurement for sensor
def get_measurements(sensor_id, date_from, date_to):
    endpoint = f"sensors/{sensor_id}/measurements"
    params = {
        "datetime_from": date_from,
        "datetime_to": date_to,
        "limit": 1000,
        "page": 1
    }
    return fetch_data(endpoint, params)
    
def save_raw_data(data, file_path):
    file_path = Path(file_path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    
    temp_path = file_path.with_suffix(".tmp")

    try:
        with open(temp_path, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=4, ensure_ascii=False)

        temp_path.replace(file_path)
    finally:
        temp_path.unlink(missing_ok=True)

def is_valid_cache(file_path):
    if not file_path.is_file():
        return False

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, dict):
            return False

        results = data.get("results")
        meta = data.get("meta")

        if not isinstance(results, list) or not results:
            return False

        if not isinstance(meta, dict):
            return False

        if meta.get("found") != len(results):
            return False

        return True

    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        return False

def backfill_measurements(sensor_id, start_date, end_date):
    current_date = start_date
    
    while current_date < end_date:
        next_date = current_date + timedelta(days=1)
        date_from = f"{current_date}T00:00:00+07:00"
        date_to = f"{next_date}T00:00:00+07:00"
        
        file_path = Path(f"data/raw/openaq/measurements/{sensor_id}/{current_date}.json")
        
        if is_valid_cache(file_path):
            logging.info("Skipping existing file for sensor %s on %s", sensor_id, current_date)
            current_date = next_date
            continue
        
        if file_path.exists():
            logging.warning(
                "Invalid cache for sensor %s on %s. Fetching again.", sensor_id, current_date
            )

            file_path.replace(file_path.with_suffix(".invalid"))

        try:
            logging.info("Extracting sensor %s for date %s", sensor_id, current_date)
            data = get_measurements(sensor_id, date_from, date_to)

            if data["meta"]["found"] > len(data["results"]):
                raise ValueError(f"Incomplete extraction for sensor {sensor_id} on {current_date}")
            elif not data["results"]:
                logging.warning("No measurements for sensor %s on %s", sensor_id, current_date)
            else:
                save_raw_data(data, file_path)
                logging.info("Saved %d records for sensor %s on %s", len(data["results"]), sensor_id, current_date)
            
        except requests.exceptions.RequestException:
            logging.error("Failed to extract sensor %s for %s", sensor_id, current_date)
            raise
            
        current_date = next_date
    
def load_locations(file_path):
    with open(file_path, "r", encoding="utf-8") as file:
        config = json.load(file)
        return config["locations"]

def backfill_all_locations(locations, start_date, end_date):
    for location in locations:
        location_id = location["location_id"]

        location_data = get_location(location_id)

        sensor_ids = get_sensor_ids(location_data, "pm25")

        file_path = f"data/raw/openaq/locations/{location_id}.json"
        save_raw_data(location_data, file_path)
        
        logging.info("Processing %s: %s", location["name"], sensor_ids)

        for sensor_id in sensor_ids:
            backfill_measurements(sensor_id, start_date, end_date)
    