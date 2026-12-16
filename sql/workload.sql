-- Synthetic data contract. Each generic service job emits eleven checkpoints.
-- A job belongs to a single shard, so all copies share the same partition.
CREATE TEMP TABLE staged AS
WITH events AS (
    SELECT job_id, checkpoint::SMALLINT AS checkpoint,
           TIMESTAMP '2025-01-01' + (job_id % 31536000) * INTERVAL 1 SECOND
           + checkpoint * INTERVAL 1 SECOND AS observed,
           (hash(job_id, checkpoint) % 300)::INTEGER AS lag_seconds
    FROM range({lo}, {hi}) AS jobs(job_id)
    CROSS JOIN range(11) AS steps(checkpoint)
), feed AS (
    SELECT *, 0 AS copy_no FROM events
    UNION ALL SELECT *, 1 FROM events WHERE job_id % 20 = 0 AND checkpoint = 10
    UNION ALL SELECT job_id, -1, observed, lag_seconds, 1
              FROM events WHERE job_id % 1000 = 0 AND checkpoint = 0
)
SELECT job_id, checkpoint, observed, observed + lag_seconds * INTERVAL 1 SECOND AS received,
       CASE WHEN checkpoint NOT BETWEEN 0 AND 10 THEN 'invalid'
            WHEN row_number() OVER (
                PARTITION BY job_id, checkpoint ORDER BY copy_no
            ) > 1 THEN 'duplicate'
            ELSE 'valid' END AS disposition
FROM feed;
