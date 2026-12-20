-- 7-day rolling average of daily counts (window frame)
WITH daily AS (
    SELECT CAST(time AS DATE) AS day, COUNT(*) AS events
    FROM quakes
    GROUP BY day
)
SELECT day, events,
       ROUND(AVG(events) OVER (ORDER BY day ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 1) AS rolling_7d
FROM daily
ORDER BY day DESC
LIMIT 60;
