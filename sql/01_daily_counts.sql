-- Pichhle 30 din mein roz kitne earthquakes aaye (M2.5+)
SELECT CAST(time AS DATE) AS day, COUNT(*) AS events, ROUND(MAX(mag), 1) AS max_mag
FROM quakes
WHERE time >= (SELECT MAX(time) FROM quakes) - INTERVAL 30 DAY
GROUP BY day
ORDER BY day DESC;
