-- 5x5 degree grid cells jahan sabse zyada activity hai
SELECT FLOOR(latitude / 5) * 5 AS lat_cell, FLOOR(longitude / 5) * 5 AS lon_cell,
       COUNT(*) AS events, ROUND(MAX(mag), 1) AS max_mag
FROM quakes
GROUP BY lat_cell, lon_cell
ORDER BY events DESC
LIMIT 15;
