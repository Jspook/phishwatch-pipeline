from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import duckdb

con = duckdb.connect("phishwatch.duckdb")

con.execute("""
    CREATE TABLE IF NOT EXISTS urls (
        url VARCHAR,
        fetched_date DATE,
        host VARCHAR,
        PRIMARY KEY (url, fetched_date)
    )
""")
con.execute("""
    CREATE TABLE IF NOT EXISTS checklist (
        filename VARCHAR PRIMARY KEY,
        loaded_at TIMESTAMP
    )
""")

files = sorted(Path("data").glob("feed-*.txt"))
loaded = {name for (name,) in con.execute("SELECT filename FROM checklist").fetchall()}

for path in files:
    if path.name in loaded:
        continue

    text = path.read_text(encoding="utf-8")
    urls = [line.strip() for line in text.splitlines() if line.strip()]
    fetched = date.fromisoformat(path.name[5:15])

    rows = [(url, fetched, urlparse(url).hostname) for url in urls]
    if rows:
        con.executemany(
            "INSERT INTO urls VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
            rows,
        )
    con.execute(
        "INSERT INTO checklist VALUES (?, ?)",
        [path.name, datetime.now(timezone.utc).replace(tzinfo=None)],
    )
    print(path.name, len(rows))

print(con.execute("SELECT COUNT(*) FROM urls").fetchone())
con.close()
