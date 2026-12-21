import os
import json
from pathlib import Path
from datetime import date, timedelta

import requests
from dotenv import load_dotenv


load_dotenv()

API_KEY = os.getenv("OPENAQ_API_KEY")
BASE_URL = "https://api.openaq.org/v3"

HEADERS = {
    "X-API-KEY": API_KEY
}

def fetch_data(endpoint, params=None):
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
    
    with open(file_path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)

def backfill_measurements(sensor_id, start_date, end_date):
    current_date = start_date
    
    while current_date < end_date:
        next_date = current_date + timedelta(days=1)
        date_from = f"{current_date}T00:00:00+07:00"
        date_to = f"{next_date}T00:00:00+07:00"
        
        file_path = Path(f"data/raw/openaq/measurements/{sensor_id}/{current_date}.json")
        
        if file_path.exists():
            print(f"Sensor {sensor_id} for {current_date} exists")
            current_date = next_date
            continue
        
        try:
            print(f"Extracting sensor {sensor_id} for date {current_date}")
            data = get_measurements(sensor_id, date_from, date_to)

            if data["meta"]["found"] > len(data["results"]):
                print(f"Incomplete extraction for {current_date}")
            elif not data["results"]:
                print(f"No measurements for {current_date}")
            else:
                save_raw_data(data, file_path)
                print(f"Saved {len(data['results'])} records")
            
        except requests.exceptions.RequestException as e:
            print(f"Failed to extract {current_date}: {e}")
            
        current_date = next_date
    
def load_locations(file_path):
    with open(file_path, "r", encoding="utf-8") as file:
        config = json.load(file)
        return config["locations"]

def backfill_all_locations(locations, start_date, end_date):
    for location in locations:
        location_id = location["location_id"]

        try:
            location_data = get_location(location_id)

            sensor_ids = get_sensor_ids(location_data, "pm25")

            file_path = f"data/raw/openaq/locations/{location_id}.json"
            save_raw_data(location_data, file_path)

            print(f"Processing {location['name']}: {sensor_ids}")

            for sensor_id in sensor_ids:
                backfill_measurements(sensor_id, start_date, end_date)

        except requests.exceptions.RequestException as e:
            print(f"Failed to retrieve location {location_id}: {e}")


if __name__ == "__main__":
    locations = load_locations("config/locations.json")

    backfill_all_locations(
        locations,
        date(2026, 12, 15),
        date(2026, 12, 22)
    )
            
    