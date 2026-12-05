# Deployment notes

## Recommended approach

Use Docker on the server. It gives the deployer one repeatable command, isolates Python dependencies, and makes handoff simpler. Docker is optional during development; the same package runs in a local virtual environment.

## Before the first crawl

1. Read the target site's terms and robots guidance.
2. Start with a small ID range and inspect the output.
3. Keep `SCRAPER_REQUESTS_PER_SECOND` at `1.0` or lower unless you have written permission to increase it.
4. Use persistent checkpoints before attempting the full ID range.
5. Monitor HTTP error rates and stop if the server starts returning throttling or access-denied responses.

## Server handoff checklist

- Install Docker Engine and Docker Compose plugin.
- Copy `.env.example` to `.env` and set a contactable User-Agent.
- Set `DATABASE_ENABLED=false` until the database vendor, target schema, and table mapping are approved.
- Put credentials only in `.env` or the server secret manager; never commit them.
- Keep `data/` and `logs/` on persistent storage or back them up.
- Run `docker compose up --build` once as a smoke test.
- Set a process manager, scheduled task, or orchestration system only after the crawl command is implemented and tested on a small range.
