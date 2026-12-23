CREATE SCHEMA IF NOT EXISTS warehouse;

-- Station dimension
CREATE TABLE IF NOT EXISTS warehouse.dim_station (
    location_id INTEGER PRIMARY KEY,
    station_name TEXT NOT NULL,
    locality TEXT,
    country TEXT NOT NULL,
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,
    timezone TEXT NOT NULL,
    provider TEXT NOT NULL,

    CHECK (latitude BETWEEN -90 AND 90),
    CHECK (longitude BETWEEN -180 AND 180)
);

-- Sensor dimension
CREATE TABLE IF NOT EXISTS warehouse.dim_sensor (
    sensor_id INTEGER PRIMARY KEY,
    location_id INTEGER NOT NULL,
    parameter TEXT NOT NULL,
    unit TEXT NOT NULL,

    FOREIGN KEY (location_id)
        REFERENCES warehouse.dim_station(location_id)
);

-- Air quality fact table
CREATE TABLE IF NOT EXISTS warehouse.fact_air_quality (
    sensor_id INTEGER NOT NULL,
    period_start_utc TIMESTAMPTZ NOT NULL,
    period_end_utc TIMESTAMPTZ NOT NULL,
    value DOUBLE PRECISION NOT NULL,
    reporting_interval INTERVAL NOT NULL,
    observed_interval INTERVAL,
    has_flags BOOLEAN NOT NULL,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (
        sensor_id,
        period_start_utc,
        period_end_utc
    ),

    FOREIGN KEY (sensor_id)
        REFERENCES warehouse.dim_sensor(sensor_id),

    CHECK (value >= 0 AND value < 'Infinity'::DOUBLE PRECISION),
    CHECK (period_end_utc > period_start_utc),
    CHECK (reporting_interval = period_end_utc - period_start_utc)
);