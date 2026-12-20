-- Sabse bade 10 earthquakes
SELECT time, mag, depth, place, latitude, longitude
FROM quakes
ORDER BY mag DESC, time DESC
LIMIT 10;
