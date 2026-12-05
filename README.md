# Stud Book Indonesia Scraper

Project foundation for collecting public horse records from Stud Book Indonesia in a controlled, resumable way.

## Runtime choices

- **Local development:** Python 3.11+ with a virtual environment. Docker is not required.
- **Server deployment:** Docker is recommended. It keeps Python and dependency versions identical across machines and mounts `data/` and `logs/` outside the container so results persist across redeploys.

## Project layout

```text
src/studbook_scraper/  Application package
tests/                 Automated tests
data/raw/              Optional raw HTML snapshots (not committed)
data/processed/        CSV, JSON, or SQLite outputs (not committed)
logs/                  Runtime logs (not committed)
docker/                Container definition
docs/                  Operational documentation
```

## Quick start without Docker

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
studbook-scraper --help
pytest
```

## Sample crawl and validation

The bounded sample mode is the first validation step. It accepts at most 20 IDs and writes
four files: `horses.csv`, `relationships.csv`, `validation_issues.csv`, and `errors.csv`.

```powershell
studbook-scraper sample --start-id 1 --end-id 10
```

`relationships.csv` uses stable numeric IDs (`child_id`, `parent_id`) and retains the names
reported by the source. `parent_in_sample` only means that the related parent was also fetched
in this particular sample; it does not invalidate an external parent link.

## Database configuration

Copy `.env.example` to `.env`, then supply the real database URL only in `.env`.
The scraper does not yet write to a database: the database vendor and existing table mapping
must be reviewed first. This avoids creating a conflicting schema or sending data to an
unintended database.

## Quick start with Docker

```powershell
Copy-Item .env.example .env
docker compose up --build
```

See [docs/deployment.md](docs/deployment.md) before running a large crawl. The crawler must use a conservative request rate, retries, checkpoints, and respect the target site's terms and robots guidance.
