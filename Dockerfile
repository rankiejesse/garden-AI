FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml ./
COPY flower_garden/ ./flower_garden/
RUN pip install --no-cache-dir . \
    && useradd --system --uid 10001 --no-create-home garden \
    && install -d -m 0700 -o garden -g garden /data

USER garden
ENV PYTHONUNBUFFERED=1 \
    FLOWER_GARDEN_WORLD_DB=/data/world.sqlite3 \
    FLOWER_GARDEN_WORLD_HOST=0.0.0.0 \
    FLOWER_GARDEN_WORLD_PORT=8765 \
    FLOWER_GARDEN_WORLD_TRANSPORT=streamable-http
EXPOSE 8765
CMD ["flower-garden-world"]
