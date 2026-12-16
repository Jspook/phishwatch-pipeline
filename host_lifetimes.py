import duckdb
con = duckdb.connect("phishwatch.duckdb", read_only=True)
con.sql("""SELECT
    host,
    MIN(fetched_date)             AS first_seen,
    MAX(fetched_date)             AS last_seen,
    COUNT(DISTINCT fetched_date)  AS days_seen,
    MAX(fetched_date) = (SELECT MAX(fetched_date) FROM urls) AS still_listed
FROM urls
GROUP BY host
ORDER BY days_seen DESC;""").show()