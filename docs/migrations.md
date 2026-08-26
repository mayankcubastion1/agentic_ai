# Migrations

## Local (SQLite)

The demo creates tables via `Base.metadata.create_all` on startup. Alembic revision `0001_initial` mirrors the same schema for Postgres environments.

```bash
# After setting SSC_DATABASE_URL=postgresql+psycopg://ssc:ssc@localhost:5432/ssc_genai
alembic upgrade head
```

## Index migrations

Do not overwrite embedding indexes in place. Build `ssc-public-embed-v2-chunk-v2`, shadow-eval, then switch `data/index/alias.json` atomically.
