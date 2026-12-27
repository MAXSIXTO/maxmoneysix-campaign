FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Packages needed by the vendored TikTok scraper (omkarcloud/tiktok-scraper, MIT).
RUN pip install --no-cache-dir bottle cheroot curl_cffi marshmallow

COPY scripts/ ./scripts/
# Fetch the MIT scraper files at a fixed commit (the repo does not store them).
RUN python3 scripts/fetch_vendor.py vendor/tiktok_scraper

COPY campaign.py server.py trends.py jobs.py tiktok.py youtube.py actors.json test_offline.py ./
COPY products*.json ./
COPY videos/ ./videos/
RUN mkdir -p queue trends

EXPOSE 10000

CMD ["python3", "server.py"]
