FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
RUN python -m pip install --upgrade pip && python -m pip install .

RUN useradd --create-home --uid 10001 scraper \
    && mkdir -p /app/data/raw /app/data/processed /app/logs \
    && chown -R scraper:scraper /app

USER scraper

ENTRYPOINT ["studbook-scraper"]
CMD ["--help"]
