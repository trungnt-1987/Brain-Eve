# Eve server

Python 3.12+ package `eve` (FastAPI modular monolith from milestone M1).

```bash
cd server
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
ruff check . && ruff format --check . && mypy && pytest
```

Module layout: see `docs/adr/0001-modular-monolith-va-cau-truc-repo.md`.
