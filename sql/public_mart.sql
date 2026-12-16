-- Week is the local calendar Monday. Half-open boundaries prevent partial weeks.
WITH calendar AS (
 SELECT w::DATE AS week_start,a::SMALLINT AS area
 FROM generate_series(DATE {lo},DATE {hi} - INTERVAL 7 DAY,INTERVAL 7 DAY) t(w)
 CROSS JOIN range(1,78) u(a)
), weekly AS (
 SELECT date_trunc('week',day)::DATE AS week_start,area,
        count(*) AS reports,countif(domestic) AS target,
        countif(domestic AND isodow(day)>5) AS weekend,
        countif(domestic AND (hour_local<6 OR hour_local>=20)) AS night
 FROM clean WHERE day >= DATE {lo} AND day < DATE {hi}
 GROUP BY 1,2
)
SELECT week_start,area,coalesce(reports,0)::INTEGER AS reports,coalesce(target,0)::INTEGER AS target,
       coalesce(weekend,0)::INTEGER AS weekend,coalesce(night,0)::INTEGER AS night
FROM calendar LEFT JOIN weekly USING(week_start,area) ORDER BY week_start,area
