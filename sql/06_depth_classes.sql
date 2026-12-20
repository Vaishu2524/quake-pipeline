-- Depth classes (seismology convention): shallow <70 km, intermediate 70-300, deep >300
SELECT CASE WHEN depth < 70 THEN 'shallow'
            WHEN depth <= 300 THEN 'intermediate'
            ELSE 'deep' END AS depth_class,
       COUNT(*) AS events, ROUND(AVG(mag), 2) AS avg_mag, ROUND(MAX(mag), 1) AS max_mag
FROM quakes
GROUP BY depth_class
ORDER BY events DESC;
