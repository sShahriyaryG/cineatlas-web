# Continuous integration

CineAtlas uses `.github/workflows/ci.yml` to check changes on GitHub-hosted Linux runners. The workflow runs on branch pushes, pull requests targeting `main`, and manual dispatch (available once the workflow is on the default branch). Push and pull request events may run separately for the same change. New runs cancel older runs of the same event and ref.

## Jobs

| Check                                    | Environment                  | Purpose                                                                                             |
| ---------------------------------------- | ---------------------------- | --------------------------------------------------------------------------------------------------- |
| Backend tests                            | Python 3.12, isolated SQLite | Run all pytest regression tests, including mocked ingestion and enrichment requests.                |
| Frontend tests and build                 | Node.js 22                   | Run the Node logic tests, TypeScript compilation, and Vite production build.                        |
| PostgreSQL migrations and API smoke test | Python 3.12, PostgreSQL 17   | Run the real migration chain on a fresh service database; check schema, backfill, and API behavior. |
| Community browser journey | Chromium, Python 3.12, Node.js 22 | Exercise the built frontend, API and migrated SQLite database together. |
| Release image and readiness | Docker Compose, PostgreSQL 17 | Build the shipping image, apply migrations, check readiness, deep links, API errors and asset cache headers, then remove the disposable stack. |

The pytest fixture explicitly selects SQLite. The PostgreSQL job therefore uses the separate `backend/ci/database_smoke.py` module instead of assuming pytest will use the service database.

## Database check

The smoke script requires an explicit `DATABASE_URL` and refuses a non-empty database. CI additionally passes `--require-postgresql` to reject SQLite. It migrates an empty database to revision `0002_movie_sources`, inserts one synthetic legacy film, upgrades to the current head, and repeats the upgrade. Before starting the API, it checks table columns, the Alembic revision and `alembic check` for model/schema drift. It then exercises normalized genres, title versus synopsis matching, director search, filmography, registration, ratings, rating filtering, and watchlist behavior, plus structured metadata, editor contributions, direct catalog administration, classification merging, permissions and audit history using FastAPI TestClient. The v0.6.0 release head is `0009_admin_audit`. Community Profiles development upgrades from that revision with a synthetic existing user, verifies private-by-default migration and preservation of the bio, and tests public discovery and owner-only profile settings. Personal Collections development upgrades from `0010_community_profiles` to `0011_personal_collections`, preserving a synthetic legacy watchlist row, and exercises watched status, duplicate-free collection membership, public access, profile privacy and deletion. Social Connections development upgrades from `0011_personal_collections` to `0012_social_connections`, preserves a synthetic watched film and collection membership, checks default relationship preferences, and exercises follows, friendship authorization, opt-in public counts, blocking and person following. Community Interactions development upgrades from `0012_social_connections` to `0013_community_interactions`, preserves a synthetic legacy review and report, and verifies reactions, reply placeholders, blocking and cleanup on the migrated schema. Activity and Notifications upgrades from `0013_community_interactions` to `0014_activity_notifications`, preserves a synthetic legacy comment, checks empty event tables and default preferences, and exercises notifications, deduplication, read-all, shared review activity, blocking and cleanup on the migrated schema. Community Refinement adds migration `0015_activity_audience` and verifies that existing category preferences are preserved while follower sharing defaults to off.

**Never run it against your application or production database.** It deliberately leaves synthetic test records and schema in its input database. Use a newly created disposable database for each run; GitHub automatically removes the PostgreSQL service at the end of the job. The service password in the YAML is a throwaway CI password, not a secret or a local development credential.

## Local regression checks

From the project root with Docker running:

```powershell
docker compose exec api python -m pytest -q
docker compose exec web node --experimental-strip-types --test tests/*.test.mjs
docker compose exec web npm run build
```

After pushing your branch, check the repository's **Actions** tab and inspect the logs for all five jobs. The PostgreSQL smoke check runs on GitHub without touching your local Docker volume. Do not run the smoke module with the normal Compose `DATABASE_URL`.

## Dependency caching and security

- pip downloads are cached using `backend/requirements.txt`.
- Frontend dependencies are locked in committed `frontend/package-lock.json`; CI uses `npm ci` for deterministic lockfile-based resolution. Python dependencies are constrained by `backend/requirements.txt` but not pinned to a full transitive lockfile.
- Workflow permissions are read-only (`contents: read`), checkout does not persist Git credentials, and every job has a 15-minute timeout.
- The workflow uses `pull_request`, not `pull_request_target`; no repository secrets, TMDB token, local database snapshot or live Wikidata/TMDB call is required by the tests.
- Official GitHub-maintained actions use major-version tags; pinning reviewed commit SHAs is an additional supply-chain hardening step for the future.
- This workflow does not deploy anything. It checks source code and build output; it does not replace browser acceptance, full PostgreSQL regression, load or security tests.

## Status badge

The README already includes this CI status badge:

```markdown
[![CI](https://github.com/sShahriyaryG/cineatlas-web/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/sShahriyaryG/cineatlas-web/actions/workflows/ci.yml)
```

The badge reports CI for `main`; its status may differ from a feature-branch pull request.

## Merge policy

Wait for all five jobs to pass on the pull request before merging. CI does not automatically enforce this policy; after the workflow has run, the repository owner can configure a branch ruleset or protection rule for `main` requiring the five named status checks. Configure the policy separately from this patch to avoid blocking the first workflow merge. Do not mark checks as required until GitHub has recorded their names.

## Community browser check

From the repository root, install the frontend packages and backend requirements. Use Python 3.12 and Node 22. These PowerShell commands make an isolated Python environment in your temporary directory. Chromium runs the built frontend against the real API and a fresh migrated SQLite database.

```powershell
npm ci --prefix frontend
$qaEnv = Join-Path $env:TEMP "cineatlas-browser-venv"
py -3.12 -m venv $qaEnv
$qaPython = Join-Path $qaEnv "Scripts/python.exe"
& $qaPython -m pip install -r backend/ci/requirements-browser.txt
& $qaPython -m playwright install chromium
Push-Location backend
& $qaPython -m ci.community_browser
Pop-Location
```

The check covers rating and watched state, hiding and revealing a spoiler with the keyboard, changing the feed audience, notification read counts and retention of keyboard focus after a refresh, returning to member search, and clearing that search when switching accounts within the same browser document. It uses both themes and desktop and mobile viewport sizes. The existing PostgreSQL job covers database upgrades, including preserving a pre-existing sharing preference at revision 0014.

The v0.8 checks also exercise snapshot inserts and updates on PostgreSQL, private genre selection and recommendation ranking. Chromium uses a synchronized catalog fixture to check saving preferences, personalized reasons, additional selections and persistence after reload. The v0.8.0 migration head was `0016_personalized_discovery`.

## v0.9 release checks

A fresh Python 3.12 install reads `backend/constraints.txt` through the requirements file. The Docker and CI installs use that same resolution. The browser check installs a specific Playwright version from `backend/ci/requirements-browser.txt`. A dependency update should run all five jobs before merging.

The PostgreSQL job upgrades through v0.8.0’s schema, creates the movie-rating index, compares SQLAlchemy metadata with the live database and checks preserved records. Pytest measures rating aggregation with both one and 32 movies and exercises a stale migration revision returning HTTP 503. Chromium tests initial keyboard navigation, the sign-in dialog, Escape and focus restoration, and focus after requesting another recommendation page.

The release-image job uses a dedicated PostgreSQL volume and placeholder origin for a loopback check. It waits for the application health check, then runs the read-only HTTP smoke script. Validate real HTTPS, the forwarded client address and browser sign-in at the selected hosting provider before exposing a deployment.
