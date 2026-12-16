-- Read only the fields that define the contract. Never persist blocks or narratives.
CREATE TEMP TABLE typed AS
WITH src AS (
 SELECT try_cast("ID" AS BIGINT) AS event_id,
        try_strptime("Date",'%m/%d/%Y %I:%M:%S %p') AS occurred,
        try_strptime("Updated On",'%m/%d/%Y %I:%M:%S %p') AS revised,
        try_cast("Community Area" AS SMALLINT) AS area,
        try_cast("Domestic" AS BOOLEAN) AS domestic
 FROM read_csv({source},all_varchar=true,header=true,strict_mode=true)
), ranked AS (
 SELECT *,row_number() OVER(PARTITION BY event_id ORDER BY revised DESC NULLS LAST,
           occurred DESC, area, domestic) AS priority FROM src
)
SELECT event_id, occurred::DATE AS day, hour(occurred)::TINYINT AS hour_local,
       revised::DATE AS revision_day,area,domestic,
       CASE WHEN event_id IS NULL OR occurred IS NULL OR domestic IS NULL THEN 'parse'
            WHEN priority>1 THEN 'duplicate'
            WHEN area IS NULL OR area NOT BETWEEN 1 AND 77 THEN 'area'
            ELSE 'accepted' END AS disposition
FROM ranked;
