# phishwatch-pipeline

**English** | [ภาษาไทย](README.th.md)

A small data pipeline that collects the free [OpenPhish](https://openphish.com/) community feed twice a day, loads it into [DuckDB](https://duckdb.org/), measures how long each phishing host stays listed, and tests whether a simple host-name classifier gets worse on newer days (concept drift).

> **No data in this repo.** OpenPhish's [terms](https://openphish.com/terms.html) allow personal and research use but forbid redistributing the feed. This public repo holds only the code. To run it, fetch your own copy of the feed (see [Quick start](#quick-start)).

## What it does

1. **Collect**: `fetch_feed.py` downloads the feed and saves it as a raw text snapshot, `data/feed-YYYY-MM-DDTHHMMZ.txt` (UTC time stamp). Raw files are the source of truth.
2. **Load**: `build_db.py` loads only new snapshots into DuckDB. A `checklist` table remembers which files were loaded, and `INSERT ... ON CONFLICT DO NOTHING` makes reruns safe (idempotent).
3. **Measure lifetimes**: `host_lifetimes.py` computes, per host, `first_seen`, `last_seen`, `days_seen`, and `still_listed`.
4. **Detect drift**: `train.py` trains a RandomForest (phishing vs. benign hosts) and compares two evaluation splits:
   - **random split**: all days shuffled together (baseline),
   - **time split**: train on older days, test on newer days.

   The gap between the two scores estimates drift. It also prints feature importance and a drop-one-feature ablation.

```
scheduled job (2x/day)
  └─ fetch_feed.py      →  data/feed-<UTC time>.txt

locally, when analysing
  └─ build_db.py        →  phishwatch.duckdb (incremental)
  └─ host_lifetimes.py  →  per-host listing duration
  └─ make_benign.py     →  benign_hosts.txt (from Tranco, once)
  └─ train.py           →  random vs. time split, drift, ablation
```

## Files

| File | Purpose |
|---|---|
| `fetch_feed.py` | Download the feed and write one snapshot file to `data/`. Does not touch the DB. |
| `build_db.py` | Load snapshot files not yet loaded into table `urls`; log each file in `checklist`. |
| `host_lifetimes.py` | One row per host: `first_seen`, `last_seen`, `days_seen`, `still_listed`. |
| `features.py` | `host_features(host)` → `length`, `digits`, `hyphens`, `vowel_ratio`. |
| `make_benign.py` | Sample 2,000 domains from the Tranco top 100k (seed 42) into `benign_hosts.txt`. |
| `train.py` | Train and evaluate the classifier with random and time-based splits. |
| `examples/fetch-workflow.yml` | GitHub Actions schedule for a **private** repo (see below). |
| `.github/workflows/ci.yml` | Public CI: installs dependencies and compiles the code. Downloads no data. |

## Data model

Table `urls`: one row per URL per day it was seen.

| Column | Type | Meaning |
|---|---|---|
| `url` | `VARCHAR` | URL from the feed |
| `fetched_date` | `DATE` | Day of the snapshot (from the file name) |
| `host` | `VARCHAR` | `urlparse(url).hostname` |

Primary key: `(url, fetched_date)`.

Table `checklist`: `filename VARCHAR PRIMARY KEY`, `loaded_at TIMESTAMP` (UTC).

**Lifetime definitions**

- `days_seen` counts days the host actually appeared in a snapshot. Days with no run are not counted.
- `still_listed = true` means the host is in the latest snapshot, so its lifetime is not finished yet (right-censored). Don't average it with hosts that already dropped off.

## Quick start

Python 3.12+.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python fetch_feed.py             # download your own snapshot into data/
python build_db.py               # load new snapshots into phishwatch.duckdb
python host_lifetimes.py         # per-host lifetimes
```

For the classifier you also need benign hosts and at least two days of snapshots:

1. Download the [Tranco](https://tranco-list.eu/) top-1M CSV to `external/top-1m.csv`.
2. `python make_benign.py`
3. `python train.py`

`data/`, `*.duckdb`, `external/` and `benign_hosts.txt` are in `.gitignore` so they are never committed here.

## Running it on a schedule

`examples/fetch-workflow.yml` runs `fetch_feed.py` at 01:17 and 12:17 UTC and **commits the snapshot into the repo**. That is why it is not in `.github/workflows/` here: in a public repo it would republish OpenPhish data.

To automate collection, copy it to `.github/workflows/fetch.yml` in your own **private** repo and remove `data/` from `.gitignore` there. (The schedule avoids minute 0 because GitHub drops more scheduled runs at the top of the hour.)

## Findings (qualitative)

From about a week of snapshots:

- The time split scored a little lower than the random split, i.e. there is a small drift signal, but the test set is still too small to call it reliable.
- `length` was by far the most important feature. Some features overlap, so removing one alone changes little.
- Many hosts appear for only one snapshot, while a few stay listed for the whole period.

Exact numbers and hosts are kept private because they are derived from the feed.

## Design notes

- **Raw files first, DB second.** Snapshots are append-only text; the DuckDB file can always be rebuilt from them.
- **One row per URL per day** rather than `first_added`/`removed` columns, so raw sightings are kept and lifetimes are computed in SQL.
- **Registrable-domain features.** `train.py` reduces both phishing and benign hosts to their registrable domain with `tldextract` (including private suffixes such as `pages.dev`), so the model can't cheat on subdomain patterns that only one side has.
- **Benign hosts have no date**, so they are split randomly in both evaluation modes; only phishing hosts are split by `first_seen`.

## Data sources and terms

- [OpenPhish community feed](https://openphish.com/): free, updated every 12 hours. Personal and research use only; no commercial use; no redistribution.
- [Tranco list](https://tranco-list.eu/): research-oriented top-sites ranking, used as benign examples.
