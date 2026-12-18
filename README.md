# Track & Cheer

Track & Cheer is a self-hosted live race tracking and cheering web app. Athletes stream GPS, heart rate, and device battery telemetry from a tracking client while friends and followers watch live on a map and send text or voice cheers back to the athlete.

If you are building a watch app, mobile app, or script to send telemetry, see [CLIENT_INTEGRATION.md](CLIENT_INTEGRATION.md).

## Features

- Live GPS, heart rate and pace/distance metrics.
- Upload GPX routes to show your planned route and predicted results to supporters.
- Scheduled race sessions and temporary practice sessions that are automatically deleted after inactivity.
- Spectators can send cheer messages using text or speech, which will will be played for the athlete.
- Users can follow athletes to receive notifications when races and/or practices start.

## Self-Hosting with Docker

Prebuilt container images are published to `ghcr.io/inukiwi/track-cheer` (for example `ghcr.io/inukiwi/track-cheer:latest`), or you can build locally from [Dockerfile](Dockerfile).

A minimal `docker-compose.yml` for production:

```yaml
services:
  db:
    image: postgres:16-alpine
    restart: unless-stopped
    environment:
      POSTGRES_USER: tc_user
      POSTGRES_PASSWORD: change-me-to-a-strong-password
      POSTGRES_DB: track_cheer
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U tc_user -d track_cheer"]
      interval: 5s
      timeout: 5s
      retries: 5
    volumes:
      - pgdata:/var/lib/postgresql/data

  app:
    image: ghcr.io/inukiwi/track-cheer:latest
    # Or build locally:
    # build: .
    restart: unless-stopped
    depends_on:
      db:
        condition: service_healthy
    ports:
      - "8196:8196"
    environment:
      POSTGRES_USER: tc_user
      POSTGRES_PASSWORD: change-me-to-a-strong-password
      POSTGRES_DB: track_cheer
      POSTGRES_HOST: db
      POSTGRES_PORT: 5432
      SECRET_KEY: replace-with-at-least-32-random-characters
      # Set to your reverse proxy IP/CIDR when behind Nginx/Caddy/Traefik
      # FORWARDED_ALLOW_IPS: 127.0.0.1
    volumes:
      - uploads:/app/uploads

volumes:
  pgdata:
  uploads:
```

Runtime notes:

- Mount `/app/uploads` on persistent storage so uploaded cheer audio recordings survive container recreations.
- When running behind a reverse proxy, make sure WebSocket upgrades on `/ws/...` are forwarded and set `FORWARDED_ALLOW_IPS` so client IPs from proxy headers are preserved for rate limiting.

## Configuration

Settings work in two layers:

1. **Startup & infrastructure environment variables**: PostgreSQL connection (`POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_HOST`, `POSTGRES_PORT`), `SECRET_KEY` (must be at least 32 characters when `DEBUG=false`), `PORT`, `UPLOAD_DIR`, `ADMIN_EMAIL`, `DEBUG`, `ENABLE_DOCS`, `ALLOWED_ORIGINS`, `RATE_LIMIT_ENABLED`, and `FORWARDED_ALLOW_IPS`. See [.env.example](.env.example) for the full list.
2. **Admin dashboard settings (`/admin`)**: `APP_BASE_URL`, registration toggle (`ALLOW_REGISTRATION`), email/SMTP settings, Web Push/VAPID settings, telemetry timeouts and batch sizes, and cheer/GPX limits. These are stored in PostgreSQL (with secrets encrypted) and take effect immediately without restarting. If you set any of these keys in `.env` or the process environment, the environment value overrides the database value and the field becomes read-only in `/admin`.

Interactive OpenAPI/Swagger docs (`/docs`, `/redoc`, `/openapi.json`) are disabled by default unless `DEBUG=true` or `ENABLE_DOCS=true`.

## Local Development

Prerequisites: Python 3.12+, `uv`, Node.js 22+, and Docker (or a local PostgreSQL 16 instance).

1. Create `.env` from the example file and set a `SECRET_KEY`:

   ```bash
   cp .env.example .env
   ```

2. Start PostgreSQL (exposed on port `5437` to match `.env.example`):

   ```bash
   docker compose up -d
   ```

3. Run migrations and start the backend (`http://127.0.0.1:8000`):

   ```bash
   cd backend
   uv sync
   uv run alembic upgrade head
   uv run uvicorn app.main:app --reload
   ```

4. Start the frontend dev server (`http://localhost:3000`, proxies `/api` and `/ws` to `http://127.0.0.1:8000` or `VITE_API_TARGET`):

   ```bash
   cd frontend
   npm ci
   npm run dev
   ```

### Linting & Tests

Backend (from `backend/`):

```bash
uv run ruff check .
uv run pytest
```

Frontend (from `frontend/`):

```bash
npm run lint
npm run build
node --test src/utils/__tests__/*.test.ts
```

## License

MIT — see [LICENSE](LICENSE).
