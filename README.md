# Bangkok Environmental Data Warehouse (BKK-EDW)

## Project Overview

I built this batch ETL pipeline to compare PM2.5 levels across Bangkok stations and check how much data supports each comparison. It collects historical readings from the OpenAQ v3 REST API, stores the raw JSON locally, and loads validated records into PostgreSQL.

The [station configuration](config/locations.json) covers Din Dang, Phra Nakhon, and Bang Khen. By default, [the pipeline](src/pipeline.py) processes the previous seven complete calendar days in Bangkok time (UTC+7). A custom date range supports historical backfills.

The initial scope covers three monitoring stations in Bangkok:
Din Dang, Phra Nakhon, and Bang Khen. These stations were selected to develop and validate the end-to-end ETL pipeline before expanding coverage to additional locations.

Station selection is configurable through `config/locations.json`.

## Tech Stack

| Component | Tools |
| --- | --- |
| Extraction and configuration | Python 3.12, Requests, python-dotenv |
| Transformation and time handling | pandas, NumPy, zoneinfo, tzdata |
| Storage and loading | Local JSON files, PostgreSQL, Psycopg 3 |
| Analysis | SQL joins, window functions, and `generate_series` |
| Testing | pytest |

Python dependencies are pinned in [requirements.txt](requirements.txt).

## System Architecture

```text
OpenAQ REST API
    ↓
Local JSON files
    ↓
pandas transformation and validation
    ↓
PostgreSQL transaction (stations → sensors → measurements)
    ↓
SQL analysis
```

The pipeline logs errors to the console and `logs/pipeline.log`. If validation fails, it stops before loading. If a database write fails, PostgreSQL rolls back the entire batch.

- [Extraction](src/extract.py) saves station metadata under `data/raw/openaq/locations/` and nonempty measurement responses under `data/raw/openaq/measurements/`.
- [Transformation and validation](src/transform.py) check required fields, duplicate measurement keys, negative values, timestamp order, reporting intervals, parameter names, units (µg/m³), and station and sensor references. Flagged readings are counted and retained.
- [Loading](src/load.py) uses PostgreSQL `INSERT ... ON CONFLICT DO UPDATE` for all three tables. Rerunning the same input is idempotent. A failed transaction leaves the raw files available for another attempt.

## Data Model

The [PostgreSQL schema](sql/schema.sql) groups three tables under `warehouse`. A station can have multiple sensors, and each sensor can report measurements over time.

| Table | Primary key | Other columns |
| --- | --- | --- |
| `dim_station` | `location_id` | `station_name`, `locality`, `country`, `latitude`, `longitude`, `timezone`, `provider` |
| `dim_sensor` | `sensor_id` | `location_id`, `parameter`, `unit` |
| `fact_air_quality` | `sensor_id`, `period_start_utc`, `period_end_utc` | `value`, `reporting_interval`, `observed_interval`, `has_flags`, `loaded_at` |

Two foreign keys link the tables.

- `dim_sensor.location_id` references `dim_station.location_id`.
- `fact_air_quality.sensor_id` references `dim_sensor.sensor_id`.

The composite primary key in `fact_air_quality` allows one reading per sensor for each distinct start and end time.

PostgreSQL checks coordinate bounds, finite nonnegative values, and positive measurement periods. The reporting interval must equal the difference between the two timestamps. Only `locality` and `observed_interval` are nullable.

## Sample Results

**December 15–23, 2026, Bangkok time** · 648 measurements across 3 stations. Of the 5 PM2.5 sensors discovered, 3 reported measurements and 2 returned no readings for this period.

| Station | Avg PM2.5 (µg/m³) | Min (µg/m³) | Max (µg/m³) | Measurements |
| --- | ---: | ---: | ---: | ---: |
| Phra Nakhon | 36.01 | 16.7 | 57.8 | 216 |
| Bang Khen | 33.04 | 14.0 | 61.4 | 216 |
| Din Dang | 28.35 | 12.3 | 40.9 | 216 |

Phra Nakhon had the highest average, while Bang Khen recorded the highest single reading. Each reporting sensor covered all 216 hours in the nine-day window. The station comparison excludes flagged readings. None were flagged in this sample.

## Quick Start

These commands use Windows PowerShell and Python 3.12 with the Python launcher. Run all commands from the repository root. You need a running PostgreSQL server, the `createdb` and `psql` command-line tools, and an [OpenAQ API key](https://explore.openaq.org/register).

### 1. Install dependencies

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. Configure the connection

Create a file named `.env` in the repository root. Replace the placeholders with your credentials. Git ignores this file.

```dotenv
OPENAQ_API_KEY=your_openaq_api_key
DB_HOST=localhost
DB_PORT=5432
DB_NAME=bkk_edw
DB_USER=postgres
DB_PASSWORD=your_postgres_password
```

The Python code reads `.env`. The PostgreSQL commands below use the example connection settings directly and may prompt for a password. Adjust them if you use another host, port, user, or database.

### 3. Initialize the warehouse

Skip the first command if the database already exists.

```powershell
createdb -h localhost -p 5432 -U postgres bkk_edw
psql -h localhost -p 5432 -U postgres -d bkk_edw -v ON_ERROR_STOP=1 -f sql/schema.sql
```

### 4. Run the pipeline

```powershell
.\.venv\Scripts\python.exe src/pipeline.py
```

Check the console or `logs/pipeline.log` for validation counts and `Database transaction committed`. The log also identifies sensor days for which OpenAQ returned no measurements.

### 5. Check freshness and coverage

Run this query in a SQL client connected to `bkk_edw`. The left join keeps sensors with zero measurements visible. The last column shows the end of the most recent reporting period in Bangkok time.

```sql
SELECT st.station_name,
       se.sensor_id,
       COUNT(f.sensor_id) AS measurements,
       MAX(f.period_end_utc) AT TIME ZONE 'Asia/Bangkok' AS latest_end_bangkok
FROM warehouse.dim_station AS st
JOIN warehouse.dim_sensor AS se USING (location_id)
LEFT JOIN warehouse.fact_air_quality AS f USING (sensor_id)
GROUP BY st.location_id, st.station_name, se.sensor_id
ORDER BY st.station_name, se.sensor_id;
```

Use the completeness query below to check for gaps within a date range.

## Analytics

[sql/analytics.sql](sql/analytics.sql) contains five queries. The first four use all loaded dates. Update the two timestamps in the final query to match the period you want to check. Both endpoints are inclusive, so a full day runs from 00:00 through 23:00 Bangkok time.

```powershell
psql -h localhost -p 5432 -U postgres -d bkk_edw -v ON_ERROR_STOP=1 -f sql/analytics.sql
```

| Analysis | Interpretation |
| --- | --- |
| Station comparison | Ranks stations by average PM2.5 and includes the minimum, maximum, and reading count. |
| Daily trends | Groups readings by station and Bangkok calendar date. |
| Day-over-day change | Returns a percentage only when the previous calendar day is available and its average is nonzero. |
| Seven-day moving average | Averages seven consecutive daily means. A missing day produces `NULL`. |
| Hourly completeness | Compares expected hourly start times with recorded periods for every sensor. |

The first four queries exclude flagged readings. Completeness counts flagged readings as present. A daily mean can represent fewer than 24 hours, so review coverage before comparing stations.

To reproduce the sample comparison when the warehouse contains other dates, replace the first query's `WHERE` clause with this filter.

```sql
WHERE f.has_flags = false
  AND f.period_start_utc >= TIMESTAMPTZ '2026-12-15 00:00:00+07'
  AND f.period_start_utc <  TIMESTAMPTZ '2026-12-24 00:00:00+07'
```

## Historical Backfills and Reruns

To load a specific period, call `run_pipeline` from the repository root. This example includes December 15–23, 2026. The end date is exclusive.

```powershell
@'
import sys
from datetime import date

sys.path.insert(0, "src")
from pipeline import run_pipeline, setup_logging

setup_logging()
run_pipeline(date(2026, 12, 15), date(2026, 12, 24))
'@ | .\.venv\Scripts\python.exe -
```

Cached measurements live at `data/raw/openaq/measurements/<sensor_id>/YYYY-MM-DD.json`. Existing files are skipped during extraction. To fetch revised data or recover from a damaged file, move the affected file outside the raw directory and rerun that date range.

## Testing

| Tests | Coverage |
| --- | --- |
| [Extraction](tests/test_extract.py) | Sensor selection, empty results, and raw JSON writes |
| [Transformation](tests/test_transform.py) | JSON parsing, type conversion, validation, and relationships |
| [PostgreSQL integration](tests/test_load.py) | Inserts, repeated loads, updates, foreign key violations, and transaction rollback |

Run the test suite from the repository root.

```powershell
.\.venv\Scripts\python.exe -m pytest tests -v
```

The [database tests](tests/test_load.py) skip when `TEST_DB_NAME` is unset. They require a separate database named exactly `bkk_edw_test` and roll back test rows. To include them, create the test database once, apply the schema, and set the variable in your PowerShell session.

```powershell
createdb -h localhost -p 5432 -U postgres bkk_edw_test
psql -h localhost -p 5432 -U postgres -d bkk_edw_test -v ON_ERROR_STOP=1 -f sql/schema.sql
$env:TEST_DB_NAME = "bkk_edw_test"
.\.venv\Scripts\python.exe -m pytest tests -v
```

Keep `DB_NAME` pointed at the main warehouse. The tests use the same host, port, user, and password as the pipeline.

## Limitations

- A successful load can still have missing hours. Empty sensor days produce warnings. If the entire date range has no measurement files, transformation stops.
- Extraction requests only the first 1,000 records per sensor per day. It stops if OpenAQ reports more records than the response contains.
- Existing measurement files are skipped without a freshness or integrity check. Transformation reads all cached station files and all sensor folders for the selected dates, including data from previously configured stations.
- Extraction and validation target `pm25` in code. Editing the `parameters` list alone does not enable other pollutants.

## Future Improvements

- Schedule daily runs and retries with Apache Airflow.
- Package the pipeline and PostgreSQL setup with Docker Compose.
- Add monitoring stations and track expected coverage per sensor.
- Build a dashboard that displays PM2.5 trends alongside missing hours.
- Expand monitoring coverage across Bangkok and surrounding provinces.
- Implement automatic station discovery using the OpenAQ API.