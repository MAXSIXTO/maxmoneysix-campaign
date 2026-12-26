# MAXMONEYSIX daily campaign

Campaign generator, trend scanner and 24/7 web service for MAXMONEYSIX LEGACY STREETWEAR.
Python 3.12 standard library only. No database. Network is used only by the trend scan
(optional packages in Docker for the vendored TikTok scraper, and optional tokens).

This is separate from the Gear Verdict affiliate campaign. It uses store links only.
It has no Amazon links and no Gear Verdict links.

## What is here

| Path | What it is |
|---|---|
| `campaign.py` | Builds one day's X post, Pinterest pin, short-video script, motion shot list and video prompt |
| `trends.py` | Finds top viral TikTok/YouTube videos and scores them. Writes `trends/YYYY-MM-DD.json` |
| `jobs.py` | Daily job (trend scan + queue + TikTok upload) and the 24/7 scheduler thread |
| `tiktok.py` | Sends the day's video to the TikTok inbox as a draft and returns the caption |
| `vendor/` | Vendored omkarcloud/tiktok-scraper (MIT) used by `trends.py` |
| `products.json` | 43 live MAXMONEYSIX apparel products pulled from `lareina.homes` (links and photos) |
| `actors.json` | Maximo and La Patrona looks and approved photos |
| `server.py` | Small HTTP server for Render |
| `queue/` | Generated daily queue files |
| `videos/` | The day's finished video, named `YYYY-MM-DD.mp4` |
| `test_offline.py` | Offline checks. No secrets, no network |
| `Dockerfile` and `render.yaml` | Render setup |

## Run by hand

```sh
python3 campaign.py --date 2026-12-24
python3 campaign.py --date 2026-12-24 --product stay-blessed-tee --actor la-patrona
python3 test_offline.py
```

By default one product is picked per day, so each video shows one shirt. The
default actor is Maximo. Pass `--product` and `--actor` to pick exact ids from
`products.json` and `actors.json` (for example `--actor la-patrona`).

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
- `POST /run` - build today's queue (`?date=`, `?product=`, `?actor=` optional)
- `GET /tiktok/login` - connect the TikTok account
- `GET /tiktok/status` - TikTok setup and last upload
- `POST /tiktok/upload` - send `videos/YYYY-MM-DD.mp4` to the TikTok inbox (`?date=` optional)

A failed run returns HTTP 500 with a clear error. The page shows a red error
banner and keeps serving the last good queue.

## 24/7 mode

The server runs a scheduler thread. Once per UTC day (default 06:00 UTC) it
runs the daily job: scan trends, then build the queue with the top trend
attached. If today has no queue when the server starts, it runs on start.

Env vars:

| Var | Use |
|---|---|
| `ENABLE_SCHEDULER` | `1` (default) or `0` = off |
| `RUN_HOUR_UTC` / `RUN_MINUTE_UTC` | Daily run time, default `6` / `0` |
| `SCHEDULER_ON_START` | `1` (default) or `0` |
| `BROWSERLESS_TOKEN` | Browserless API token (free plan) |
| `YOUTUBE_API_KEY` | YouTube Data API key (free) |
| `TIKTOK_UPLOAD_ON_DAILY` | `1` (default) or `0` = do not auto-upload |

Extra endpoints:

- `POST /daily` - run the daily job now (`?date=`, `?product=`, `?actor=` optional)
- `GET /trends/latest` - latest trend scan JSON
- `GET /schedule` - scheduler state and last daily job

`POST /run` builds only the queue. `GET /run` returns 405.

Note: a Render free web service sleeps after about 15 minutes with no traffic,
so the scheduler stops while it sleeps. It catches up on the next request or
restart. For true 24/7, upgrade the plan or send a request every 10 minutes.

## TikTok inbox upload

Put the day's finished video at `videos/YYYY-MM-DD.mp4` (or `.mov` or `.webm`).
The daily job sends it to the TikTok inbox as a draft after it builds the queue.
`POST /tiktok/upload` does the same by hand. Set `TIKTOK_UPLOAD_ON_DAILY=0`
to turn off the automatic upload.

The upload uses the sandbox scope `video.upload`. TikTok inbox drafts do not
take a caption from the API. The caption from the day's queue (it has
"Paid link." and the `lareina.homes` link) is returned in the upload result
and saved in `state/tiktok_latest.json`. Paste it in TikTok before posting.

TikTok env vars: `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`,
`TIKTOK_REDIRECT_URI`, `TIKTOK_REFRESH_TOKEN`. Add `RENDER_API_KEY` and
`RENDER_SERVICE_ID` so a rotated refresh token is saved to the Render service
and survives a restart. Without them, the token is kept in `state/` only and a
restart needs a new login at `/tiktok/login`.

## Pending inputs

- Approved photo of Maximo in the MAXMONEYSIX LEGACY look (`actors.json`).
- Optional: approved photo of La Patrona in the MAXMONEYSIX look.
- A video generation tool for animated clips. `campaign.py` outputs the script,
motion shot list and an image-to-video prompt, but it does not render video.

Store links and product photos are filled from the live store. Edit
`actors.json` with photo URLs, then run `/run` or `campaign.py` again.

## Render

Use Docker runtime with the root `Dockerfile` and health check path `/ok`.
The service reads `PORT` from Render. `BROWSERLESS_TOKEN` and `YOUTUBE_API_KEY`
are optional. Without them, the scan uses the vendored TikTok scraper and tikwm.

`/run`, `/daily` and the scheduler write files inside the running container only.
A restart or deploy resets the queue to the files committed in the repo.
