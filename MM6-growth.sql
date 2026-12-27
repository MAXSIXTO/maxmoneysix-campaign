-- Read only. Compare each latest video with its most recent earlier observation at least one hour apart.
WITH observations AS (
 SELECT captured, json_extract(item.value,'$.video_id') AS id,
        json_extract(item.value,'$.title') AS title,
        json_extract(item.value,'$.views') AS views
 FROM mm6_scans, json_each(snapshot,'$.candidates') AS item
), pairs AS (
 SELECT a.*, b.captured AS prior_time, b.views AS prior_views,
        ROW_NUMBER() OVER (PARTITION BY a.id ORDER BY b.captured DESC) AS recency
 FROM observations a LEFT JOIN observations b ON a.id=b.id
 AND unixepoch(a.captured)-unixepoch(b.captured)>=3600
 WHERE a.captured=(SELECT MAX(captured) FROM mm6_scans)
)
SELECT id,title,prior_time,prior_views,captured,views,
 CASE WHEN views>=prior_views THEN ROUND((views-prior_views)*3600.0/(unixepoch(captured)-unixepoch(prior_time)),2) END AS views_per_hour
FROM pairs WHERE recency=1 ORDER BY views_per_hour DESC;
