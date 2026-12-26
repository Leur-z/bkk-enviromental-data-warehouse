import json
from src.extract import get_sensor_ids, is_valid_cache
from src.extract import get_sensor_ids, save_raw_data

def test_get_sensor_ids():
    location_data = {
        "results": [
            {
                "sensors": [
                    {"id": 101, "parameter": {"name": "pm25"}},
                    {"id": 102, "parameter": {"name": "pm10"}},
                    {"id": 103, "parameter": {"name": "pm25"}}
                ]
            }
        ]
    }

    result = get_sensor_ids(location_data, "pm25")

    assert result == [101, 103]
    
    
def test_get_sensor_ids_empty_results():
    location_data = {
        "results": []
    }
    
    result = get_sensor_ids(location_data, "pm25")
    assert result == []
    
    
def test_get_sensor_ids_no_matching_parameter():
    location_data = {
        "results": [
            {
                "sensors": [
                    {"id": 101, "parameter": {"name": "pm10"}},
                    {"id": 102, "parameter": {"name": "pm10"}},
                    {"id": 103, "parameter": {"name": "pm10"}}
                ]
            }
        ]
    }
    
    result = get_sensor_ids(location_data, "pm25")
    assert result == []
    
    
def test_save_raw_data(tmp_path):
    data = {
        "results": [
            {"id": 101, "value": 25.5}
        ]
    }

    file_path = tmp_path / "raw" / "test.json"
    save_raw_data(data, file_path)
    assert file_path.exists()
    
    with open(file_path, "r", encoding="utf-8") as f:
        result = json.load(f)
    assert result == data
    
def test_valid_cache(tmp_path):
    data = {
        "meta": {"found": 1},
        "results": [{"value": 25.5}]
    }

    file_path = tmp_path / "test.json"
    save_raw_data(data, file_path)

    assert is_valid_cache(file_path) is True