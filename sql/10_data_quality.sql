-- Data quality check: null, duplicate, out-of-range rows (sab 0 hone chahiye)
SELECT
    COUNT(*) AS total_rows,
    COUNT(*) - COUNT(DISTINCT id) AS duplicate_ids,
    SUM(CASE WHEN mag IS NULL OR latitude IS NULL OR longitude IS NULL THEN 1 ELSE 0 END) AS null_core_fields,
    SUM(CASE WHEN latitude NOT BETWEEN -90 AND 90 OR longitude NOT BETWEEN -180 AND 180 THEN 1 ELSE 0 END) AS bad_coords,
    SUM(CASE WHEN depth < 0 THEN 1 ELSE 0 END) AS negative_depth
FROM quakes;
