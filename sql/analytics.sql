-- Which station has the highest average reported PM2.5?
-- Exclude flagged measurements from the calculation.
SELECT
    st.station_name,
    ROUND(AVG(f.value)::numeric, 2) avg_pm25,
    MIN(f.value) min_pm25,
    MAX(f.value) max_pm25,
    COUNT(*) total_measurements
FROM warehouse.dim_station st
JOIN warehouse.dim_sensor se
    ON st.location_id = se.location_id
JOIN warehouse.fact_air_quality f
    ON se.sensor_id = f.sensor_id
WHERE f.has_flags = false
GROUP BY st.location_id, st.station_name
ORDER BY avg_pm25 desc;


-- Daily PM2.5 Trends
-- Convert UTC timestamps to Bangkok local time before grouping.
SELECT
	(f.period_start_utc AT TIME ZONE 'ASIA/BANGKOK')::date measurement_date,
    st.station_name,
    ROUND(AVG(f.value)::numeric, 2) avg_pm25,
    COUNT(*) total_measurements
FROM warehouse.dim_station st
JOIN warehouse.dim_sensor se
    ON st.location_id = se.location_id
JOIN warehouse.fact_air_quality f
    ON se.sensor_id = f.sensor_id
WHERE f.has_flags = false
GROUP BY st.location_id, st.station_name, measurement_date
ORDER BY measurement_date asc, station_name asc;


-- Day-over-day percentage change
-- Use LAG() to retrieve the previous available day's average.
-- Use NULLIF() to prevent division by zero.
WITH daily_avg AS (
	SELECT
		(f.period_start_utc AT TIME ZONE 'ASIA/BANGKOK')::date measurement_date,
	    st.station_name,
		st.location_id,
	    AVG(f.value)::numeric avg_pm25
	FROM warehouse.dim_station st
	JOIN warehouse.dim_sensor se
	    ON st.location_id = se.location_id
	JOIN warehouse.fact_air_quality f
	    ON se.sensor_id = f.sensor_id
	WHERE f.has_flags = false
	GROUP BY st.station_name, st.location_id, measurement_date
),
previous_day AS (
	SELECT
		measurement_date,
		location_id,
	    station_name,
		avg_pm25,
	    LAG(avg_pm25) OVER (
			PARTITION BY location_id
			ORDER BY measurement_date
		) previous_avg,
        LAG(measurement_date) OVER (
            PARTITION BY location_id
            ORDER BY measurement_date
        ) previous_date
	FROM daily_avg
) 

SELECT 
	measurement_date,
	station_name,
	ROUND(avg_pm25, 2) avg_pm25,
	ROUND(previous_avg, 2) previous_avg,
	CASE
        WHEN previous_date = measurement_date - 1
        THEN ROUND((avg_pm25 - previous_avg) * 100
            / NULLIF(previous_avg, 0), 2)
        ELSE NULL
    END change_pct
FROM previous_day
ORDER BY station_name, measurement_date;


-- Seven-day moving average
-- Calculate the average over seven consecutive calendar days.
-- Return NULL if any day is missing.
WITH daily_avg AS (
	SELECT
		(f.period_start_utc AT TIME ZONE 'ASIA/BANGKOK')::date measurement_date,
	    st.station_name,
		st.location_id,
	    AVG(f.value)::numeric avg_pm25
	FROM warehouse.dim_station st
	JOIN warehouse.dim_sensor se
	    ON st.location_id = se.location_id
	JOIN warehouse.fact_air_quality f
	    ON se.sensor_id = f.sensor_id
	WHERE f.has_flags = false
	GROUP BY st.station_name, st.location_id, measurement_date
)

SELECT
    measurement_date,
    station_name,
    ROUND(avg_pm25, 2) AS avg_pm25,

    CASE
        WHEN COUNT(*) OVER w = 7
        THEN ROUND(AVG(avg_pm25) OVER w, 2)
        ELSE NULL
    END AS moving_avg_7d

FROM daily_avg

WINDOW w AS (
    PARTITION BY location_id
    ORDER BY measurement_date
    RANGE BETWEEN INTERVAL '6 days' PRECEDING AND CURRENT ROW
)
ORDER BY station_name, measurement_date;


-- Data Completeness
-- Adjust the start and end timestamps below to check a different period.
-- Both timestamps are inclusive and use Bangkok local time (UTC+7).
-- Compare expected and actual hourly measurements for each sensor.
WITH expected_hours AS (
    SELECT generate_series(
       '2026-12-15 00:00:00+07'::timestamptz,
	   '2026-12-23 23:00:00+07'::timestamptz,
	   INTERVAL '1 hour'
	) AS expected_hour
),
expected_measurements AS (
    SELECT
        se.sensor_id,
        eh.expected_hour
    FROM warehouse.dim_sensor se
    CROSS JOIN expected_hours eh
)

SELECT
    em.sensor_id,
    COUNT(DISTINCT em.expected_hour) AS expected_hours,
    COUNT(DISTINCT f.period_start_utc) AS actual_hours,
    COUNT(DISTINCT em.expected_hour)
        FILTER (WHERE f.sensor_id IS NULL) AS missing_hours,
    ROUND(COUNT(DISTINCT f.period_start_utc) * 100.0 / COUNT(DISTINCT em.expected_hour), 2) AS completeness_pct
FROM expected_measurements em
LEFT JOIN warehouse.fact_air_quality f
    ON em.sensor_id = f.sensor_id
    AND em.expected_hour = f.period_start_utc
GROUP BY em.sensor_id
ORDER BY completeness_pct DESC;