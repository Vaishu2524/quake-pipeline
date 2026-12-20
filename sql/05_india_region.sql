-- India + Himalaya + Andaman box mein M4+ events, har saal
SELECT YEAR(time) AS year, COUNT(*) AS m4_plus, ROUND(AVG(mag), 2) AS avg_mag
FROM quakes
WHERE latitude BETWEEN 5 AND 38 AND longitude BETWEEN 65 AND 98 AND mag >= 4
GROUP BY year
ORDER BY year;
