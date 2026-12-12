# Project Rules

Monorepo for **Track & Cheer**, a self-hosted live race tracking and cheering web app split into `backend/` (FastAPI) and `frontend/` (Vue 3).

## Backend (`backend/`)

- Stack: Python 3.12+, FastAPI, SQLAlchemy (async + `asyncpg`), PostgreSQL, Alembic, Pydantic Settings
- Package Manager: `uv` (`pyproject.toml`, `uv.lock`)
- Structure: `app/api/` (HTTP & WebSocket routes), `app/core/` (config, database, security, middleware, rate limiting), `app/crud/`, `app/lib/`, `app/models/`, `app/schemas/`
- Commands (run in `backend/`): `uv run ruff check .` and `uv run pytest`

## Frontend (`frontend/`)

- Framework: Vue 3 + TypeScript + Vite
- UI Library: `@m3e/web` Material 3 Expressive Web Components
- State & Routing: Pinia + Vue Router
- Styling: Rely on `<m3e-theme>` and M3 design tokens (`--md-sys-*`); keep custom CSS strictly minimal (layout/spacing only).
- Commands (run in `frontend/`): `npm run lint`, `npm run build`, and `node --test src/utils/__tests__/*.test.ts`
