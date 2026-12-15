# Project guidance

## What this repository is

This is a Django project for ingesting and serving client transaction data. The main Django app is `transactions/`; project configuration and URL routing live in `config/`. The supplied CSV is `data/client_transactions_may_oct_2026.csv`.

The README describes intended data-cleaning rules and API behavior, but still contains TODOs. Treat those sections as plans until they are implemented and verified in code. Do not claim an endpoint, ingestion command, or output is available based on the README alone.

## Working in this codebase

- Read the relevant models, URLs, views, management commands, and migrations before changing data behavior.
- Check `git status` before editing and preserve unrelated user changes.
- Keep money calculations in `Decimal`/database decimal fields; avoid converting monetary values to binary floating point.
- Preserve the distinction between accepted transactions and data-quality/quarantined records. Record assumptions and corrections so their provenance remains inspectable.
- Treat ambiguous dates and entity aliases as explicit assumptions; do not silently infer business meaning from names or values.
- Keep this file and the README aligned with implemented behavior. Remove or resolve TODOs only when confirmed by the code or a completed run.

## Commands and environment

- Python dependencies are listed in `requirements.txt`; the repository includes a local `.venv`.
- Django's entry point is `python manage.py`.
- Database configuration is environment-based; use `.env.example` as the template and never print, commit, or expose `.env` secrets.
- Before running ingestion or database commands, inspect the available management commands and current settings. Do not assume PostgreSQL is available or that a command is safe to rerun.
- Use `python manage.py check` for Django configuration checks when verification is requested and the environment supports it.

## Change expectations

- Add or update migrations when changing Django models.
- Keep API response shapes and data-cleaning decisions documented when they change.
- Prefer focused changes that fit the existing Django structure; avoid adding dependencies or infrastructure without a clear need.
