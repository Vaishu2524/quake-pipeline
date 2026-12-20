-- Har mahine ka sabse bada earthquake (window function: ROW_NUMBER + PARTITION BY)
SELECT month, time, mag, place
FROM (
    SELECT DATE_TRUNC('month', time) AS month, time, mag, place,
           ROW_NUMBER() OVER (PARTITION BY DATE_TRUNC('month', time) ORDER BY mag DESC) AS rn
    FROM quakes
)
WHERE rn = 1
ORDER BY month DESC;
