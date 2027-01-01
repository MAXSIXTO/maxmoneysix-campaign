FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY reina_scout.py campaign.py pack.py presend.py manual.py server.py trends.py jobs.py media.py looks.txt youtube.py actors.json test_offline.py ./
COPY products*.json ./
COPY videos/ ./videos/
RUN mkdir -p queue trends

EXPOSE 10000

CMD ["python3", "server.py"]
