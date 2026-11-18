# JoL

AI project that helps tourists travel freely in Kazakhstan.

iOS app that builds a day-by-day route around Almaty for a tourist's dates, budget and wishes,
then adapts it to weather and crowds. Product logic: `JoL_SSOT.md` (project docs).
Development plan: `JoL_dev_phases.md`. Phase decisions: [`docs/decisions.md`](docs/decisions.md).

```
server/   FastAPI + PostgreSQL/PostGIS + SQLAdmin + APScheduler
ios/      SwiftUI app (XcodeGen) + JoLKit Swift package (UI, Domain, Network, Storage, Map, Features)
openapi/  openapi.json — generated from the server, source of the Swift client
```

## Server

```bash
cp .env.example .env
docker compose up --build            # API :8000, admin :8000/admin, MinIO :9001
docker compose exec api python -m app.cli create-staff you@example.com --role admin
```

Phase 1 data and map:

```bash
docker compose exec api python -m app.cli seed-dishes
docker compose exec api python -m app.cli import-osm seed       # needs internet (Overpass API)
./server/scripts/build_tiles.sh && docker compose up -d tiles   # Almaty vector tiles
docker compose exec api python -m app.cli places-report         # editorial progress
```

Editors: see [`docs/content-guide.md`](docs/content-guide.md).

Without Docker:

```bash
cd server && python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload
pytest                                # tests marked `db` need DATABASE_URL with PostGIS
```

## iOS

Requires Xcode 16+, iOS 17 simulator or device.

```bash
brew install xcodegen
./ios/scripts/fetch-fonts.sh          # Lora + Manrope (optional; system fonts otherwise)
cd ios && xcodegen generate && open JoL.xcodeproj
```

Xcode asks to trust the `OpenAPIGenerator` build plugin on first build — allow it: the network
layer is generated from `JoLNetwork/openapi.json` at compile time, there are no hand-written DTOs.
Debug builds talk to `http://localhost:8000` (`ios/Config/Debug.xcconfig`); on a physical iPhone
put your Mac's LAN IP there.

## API contract

The server is the source of truth. After changing an endpoint:

```bash
./ios/scripts/sync-openapi.sh         # exports openapi/openapi.json and copies it into JoLNetwork
```

CI regenerates the schema on every server build, commits it on `main`, and fails a PR if it is stale.

## CI

- `.github/workflows/server.yml` — ruff, migrations up/down/up on PostGIS, OpenAPI export, pytest.
- `.github/workflows/ios.yml` — schema sync check, JoLKit unit tests, app build; manual run with
  `testflight: true` uploads to internal TestFlight via fastlane.
  Secrets: `ASC_KEY_ID`, `ASC_ISSUER_ID`, `ASC_KEY_P8_BASE64`, `FASTLANE_TEAM_ID`,
  `MATCH_GIT_URL`, `MATCH_PASSWORD`, `JOL_SENTRY_DSN`.
