-- Magnitude bands: Gutenberg-Richter dikhta hai (har +1 magnitude pe ~10x kam events)
SELECT FLOOR(mag) AS band, COUNT(*) AS events,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct
FROM quakes
GROUP BY band
ORDER BY band;
