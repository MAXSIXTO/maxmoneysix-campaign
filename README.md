# MAXMONEYSIX daily campaign

Campaign generator, trend scanner and 24/7 web service for MAXMONEYSIX LEGACY STREETWEAR.
Python 3.12 standard library. Publishing uses YouTube OAuth and a Cloudflare Worker backed by D1. The local preview requires FFmpeg and curl.

This is separate from the Gear Verdict affiliate campaign. It uses store links only.
It has no Amazon links and no Gear Verdict links.

## What is here

| Path | What it is |
|---|---|
| `campaign.py` | Builds one day's X post, Pinterest pin, short-video script, motion shot list and video prompt |
| `pack.py` | Builds the day's high-volume PROHIBIDO pack: many slots, each with an X post, a Pinterest pin and a short-video script |
| `products.json` | Previously catalogued MAXMONEYSIX apparel products pulled from `lareina.homes` (links and photos) |
| `actors.json` | Maximo and La Patrona looks and approved photos |
| `server.py` | Small HTTP server for Render |
| `queue/` | Generated daily queue and pack files |
| `videos/` | The day's finished video, named `YYYY-MM-DD.mp4` |
| `test_offline.py` | Offline checks. No secrets, no network |
| `pipeline/` | LangGraph pipeline: scout -> verify -> analyze -> produce -> publish -> measure (local only, not on Render) |
| `pattern-library/` | REINA video pattern library (graphify graph + raw analysis reports) |
| `test_pipeline.py` | Offline checks for the pipeline package. No secrets, no network |
| `Dockerfile` and `render.yaml` | Render setup |

## Run by hand

```sh
python3 campaign.py --date 2026-12-24
python3 campaign.py --date 2026-12-24 --product stay-blessed-tee --actor la-patrona
python3 pack.py --date 2027-01-02 --slots 12
python3 test_offline.py
```

By default one product is picked per day, so each video shows one shirt. The
default actor is Maximo. Pass `--product` and `--actor` to pick exact ids from
`products.json` and `actors.json` (for example `--actor la-patrona`).

## The daily pack

The daily job also writes a high-volume pack: `queue/YYYY-MM-DD.pack.json`,
`.md` and `.csv`. Each of the `MM6_PACK_SLOTS` slots (default 12, max 120)
carries an X post, a Pinterest pin and an 18-30 second short-video script in
the PROHIBIDO format (Forbidden Narco Romance). Slots are spaced evenly across
the UTC day and use one continuous series part number. The CSV has one row per
post and is ready for a bulk scheduler. Set `MM6_PACK_SLOTS` in Render to
change the daily volume. At 120 slots the pack is 360 posts per day.

## Run the pipeline

The LangGraph pipeline researches, ranks and queues a day, then optionally
uploads and measures. Local only — needs
`python -m pip install -r pipeline/requirements.txt` plus
`graphify install --platform claude` (one time). Never runs on Render.

```sh
python3 -m pipeline.run                    # full pass, no upload
python3 -m pipeline.run --stage scout      # one stage (scout|verify|analyze|produce|render|publish|measure)
python3 -m pipeline.run --date 2026-12-27  # pin the queue date
python3 -m pipeline.run --publish          # full pass + YouTube upload
python3 -m pipeline.run --stage measure    # just our channel's performance
python3 -m pipeline.render_video           # just build the day's Short
python3 test_pipeline.py                   # offline checks
```

Nodes: `scout` (YouTube API lane + Playwright search lane), `verify` (dedupe,
positive-growth-first ranking), `analyze` (graphify pattern query, writes
`pattern-library/pending/<date>.json`), `produce` (queue files + REINA pattern
section + five hook variants covering all six psychology frameworks, appended
to `trends/hooks.jsonl`), `render` (ffmpeg Short: Ken Burns over product
photos, primary hook burned in first, store end card last, Windows
System.Speech voiceover; output `videos/<date>.mp4`), `publish` (skipped
unless `--publish`; uploads are private when `MM6_UPLOAD_PRIVACY=private`),
`measure` (YouTube Analytics for every video on our channel into
`trends/our_performance.json`, stamps the hook ledger with views + avg view %).

Secrets come from the environment and are never logged. When
`RENDER_API_KEY` is set, the measure/publish stages pull the missing YouTube
env vars from Render into the process in-memory only (never printed, never
written). The Cloudflare ledger is write-only by design — SELECT is rejected —
so local `trends/published.json` supplies day-to-video joins.

## Run the server

```sh
python3 server.py
```

The server reads `PORT` (default `10000`) and binds to `0.0.0.0`.

Endpoints:

- `GET /ok` - health check
- `GET /` - HTML page with the latest queue markdown
- `GET /latest.md` and `GET /latest.json` - latest queue files
- `GET /dates` - list of available queue dates
- `GET /queue/YYYY-MM-DD.md` or `.json` - one day's queue
- `GET /products` and `GET /actors` - current source data
- `GET /status` - last `/run` result
- `GET /pack/latest.json`, `.md`, `.csv` - the day's high-volume pack
- `GET /pack/YYYY-MM-DD.json`, `.md`, `.csv` - one day's pack
- `POST /run` - build today's queue (`?date=`, `?product=`, `?actor=` optional)

A failed run returns HTTP 500 with a clear error. The page shows a red error
banner and keeps serving the last good queue.

## 24/7 mode

The server runs a scheduler thread. Once per UTC day (default 06:00 UTC) it
runs the daily job: scan trends, build the queue, then build the daily pack.
If today has no queue when the server starts, it runs on start.

Env vars:

| Var | Use |
|---|---|
| `ENABLE_SCHEDULER` | `1` (default) or `0` = off |
| `RUN_HOUR_UTC` / `RUN_MINUTE_UTC` | Daily run time, default `6` / `0` |
| `SCHEDULER_ON_START` | `1` (default) or `0` |
| `YOUTUBE_API_KEY` | YouTube Data API key (free) |
| `MM6_PACK_SLOTS` | Pack slots per day, default 12, max 120 (120 = 360 posts per day) |

Extra endpoints:

- `POST /daily` - run the daily job now (`?date=`, `?product=`, `?actor=` optional)
- `GET /trends/latest` - latest trend scan JSON
- `GET /schedule` - scheduler state and last daily job

`POST /run` builds only the queue. `GET /run` returns 405.

Note: a Render free web service sleeps after about 15 minutes with no traffic,
so the scheduler stops while it sleeps. It catches up on the next request or
restart. For true 24/7, upgrade the plan or send a request every 10 minutes.

## Render

Use Docker runtime with the root `Dockerfile` and health check path `/ok`.

`/run`, `/daily` and the scheduler write files inside the running container only.
A restart or deploy resets the queue to the files committed in the repo.
