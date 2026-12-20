-- Monthly count aur month-over-month change (window function: LAG)
WITH monthly AS (
    SELECT DATE_TRUNC('month', time) AS month, COUNT(*) AS events
    FROM quakes
    GROUP BY month
)
SELECT month, events,
       LAG(events) OVER (ORDER BY month) AS prev_month,
       ROUND(100.0 * (events - LAG(events) OVER (ORDER BY month))
             / LAG(events) OVER (ORDER BY month), 1) AS mom_change_pct
FROM monthly
ORDER BY month DESC;
