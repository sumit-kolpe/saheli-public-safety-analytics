-- Sum counts to roll up shards. Never average the shard percentages.
SELECT observed::DATE AS day, checkpoint,
       count(*)::BIGINT AS events,
       countif(received - observed > INTERVAL 120 SECOND)::BIGINT AS late
FROM {source}
GROUP BY 1, 2
