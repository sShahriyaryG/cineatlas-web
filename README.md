# CineAtlas · Full-stack movie discovery

[![CI](https://github.com/sShahriyaryG/cineatlas-web/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/sShahriyaryG/cineatlas-web/actions/workflows/ci.yml)

**v0.9.0 · Release Readiness · Development / portfolio release**

CineAtlas is a full-stack movie discovery and catalog management platform evolved from an IMDb-style Python university project. It combines a relational movie catalog, reproducible data ingestion and enrichment, advanced search, a personal library and dashboard, user reviews, and role-based editorial workflows.

## Features

- **Personalized workspace:** signed-in homepage, Explore and Library destinations, responsive navigation, session-aware Back actions and Light, Dark and System appearance modes.
- **Cinema catalog:** structured movie titles, aliases, release dates and status, production countries, original and spoken languages, age certifications, tags, soundtracks, quotations and trailers. Person records support biographies, aliases, dates, birthplace, independently sourced nationalities and filmographies. Metadata is optional where unavailable.
- **Discovery directories:** browse films, people, genres, countries, languages and tags, with shareable category and record pages, linked cast/crew and responsive pagination.
- **Unified search:** search movies and people together, with advanced movie filters for classifications, credited roles, release year, runtime and community ratings. Results and directory pages preserve navigable URLs.
- **Personal library and reviews:** registration, 1–10 movie ratings, reviews with spoiler controls, review reports, a private watchlist, personal ratings and personalized film suggestions with reasons.
- **Editor Workspace:** create movie/person drafts, propose new records or metadata/credit corrections, track submission status and review personal contribution history. Existing synopsis proposals share the unified contribution timeline.
- **Admin Studio:** directly create/edit/delete movies and people, reconcile genres/countries/languages/tags, manage member/editor roles and account restrictions, moderate review reports, review editorial contributions and inspect administrative audit history. Admins see Admin Studio as their management destination; editors see Editor Workspace.
- **Social connections:** independent member follows, mutual friendships, followed catalog people, blocking and opt-in relationship lists. See [Social connections](docs/social-connections.md).
- **Activity and notifications:** private in-app notifications, unread counts, opt-in community activity and friends-only sharing by default, an option to include followers, and notification preferences. See [Activity and notifications](docs/activity-notifications.md).
- **Community interactions:** review and comment reactions, threaded discussions, spoiler protection, personal review management, comment reporting and moderation. See [Community interactions](docs/community-interactions.md).
- **Personal collections:** watched status, custom private/public movie lists, poster covers, manual ordering, title/year filters, sorting and public profile integration. The legacy watchlist is preserved. See [Personal collections](docs/personal-collections.md).
- **Community profiles:** opt-in public profiles, display names, bios, safe avatar uploads and search-driven member discovery. See [Community profiles](docs/community-profiles.md).
- **Account security:** revocable browser sessions in HttpOnly cookies, Remember me, active-session management, password changes, authentication rate limits, security event logging and bearer authentication for API clients.
- **Data engineering:** Wikidata SPARQL/CSV import, optional TMDB enrichment for linked movies and people, source identity tracking, provenance, manual metadata override protection, dry runs and repeat-import safeguards.
- **Personalized discovery and synchronization:** private favorite genres, recommendations from viewing history and followed people, and previewable Wikidata catalog updates. See [For You](docs/personalized-discovery.md) and [catalog sync](docs/catalog-sync.md).
- **Quality:** backend and frontend regression tests, a TypeScript production build, PostgreSQL 17 Alembic migration/API smoke checks in GitHub Actions, and separate QA acceptance testing.

## Architecture

```mermaid
flowchart LR
    Browser[React / TypeScript] -->|HttpOnly cookie + session ID| API[FastAPI]
    API --> ORM[SQLAlchemy]
    ORM --> DB[(PostgreSQL 17)]
    WD[Wikidata SPARQL] --> ETL[Python ingestion CLI]
    ETL --> DB
    TMDB[TMDB REST API] --> Enrich[Python enrichment CLI]
    Enrich --> DB
    Migrations[Alembic] --> DB
```

The browser uses an HttpOnly session cookie and a non-secret session identifier; the API validates persistent session records and current permissions. External API clients can use bearer credentials. The browser communicates with the application API; external data is acquired by separate backend commands, not by browser-side API calls. Movie ratings and reviews are generated by CineAtlas users, not imported from TMDB.

| Layer | Technology |
| --- | --- |
| Frontend | React 19, TypeScript, Vite |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Argon2 password hashing |
| Database | PostgreSQL 17, Alembic; SQLite for lightweight development/tests |
| Data pipelines | SPARQL, CSV, REST, HTTPX |
| Tooling | Docker Compose, pytest, Node.js 22 test runner, GitHub Actions |

## Quick start

Prerequisites: Git and Docker with Docker Compose (Docker Desktop is suitable on Windows). Run from the repository root:

```sh
git clone https://github.com/sShahriyaryG/cineatlas-web.git
cd cineatlas-web
docker compose up -d --build
```

- Web application: <http://localhost:5173>
- API documentation: <http://localhost:8000/docs>
- API health endpoint: <http://localhost:8000/api/health>

The backend applies Alembic migrations on startup. A fresh database starts without the locally imported catalog or user accounts. Populate the catalog using the optional pipeline below, or create movies through Admin Studio. Default Compose credentials and HTTP cookie settings are for local development only; do not expose this setup publicly. Use the same hostname for the web and API (the links above use `localhost`).

To stop the containers while retaining the database, run `docker compose stop` (or `docker compose down` to remove containers without deleting named volumes). **Never use `docker compose down -v` unless you intentionally want to destroy the stored database.** Back up important data before upgrades.

### Release deployment and readiness

Your usual local app still runs with `docker compose` at ports 5173 and 8000, now bound to the local machine. The optional release stack serves the compiled frontend and API on one origin, runs as a non-root user and expects an HTTPS reverse proxy. Its default project has a separate database volume. The deployment guide includes staging, backup verification, recovery and proxy configuration. [Release deployment and recovery](docs/release-deployment.md)

Use `/api/health` for liveness and `/api/ready` to confirm that the database is reachable at the expected Alembic revision. Readiness reports 503 while the schema is missing or behind.

### Upgrading an existing local catalog

Run these PowerShell commands from your usual checkout with its PostgreSQL service running. Use the same Compose project that holds your catalog. The timestamp gives each backup a separate filename. To pause application writes during the backup and upgrade, run `docker compose stop api web` first.

```powershell
$dump = "cineatlas-before-v0.9.0-$(Get-Date -Format 'yyyyMMdd-HHmmss').dump"
New-Item -ItemType Directory -Force legacy -ErrorAction Stop | Out-Null
docker compose exec -T db pg_dump -U cineatlas -d cineatlas -Fc -f "/tmp/$dump"
if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL backup failed.' }
docker compose exec -T db pg_restore -l "/tmp/$dump" | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Could not list the archive contents.' }
docker compose cp "db:/tmp/$dump" "./legacy/$dump"
if ($LASTEXITCODE -ne 0) { throw 'Could not copy the backup to Windows.' }
Get-Item "./legacy/$dump" -ErrorAction Stop | Select-Object FullName, Length
```

After the backup is on Windows and your update is applied, rebuild and inspect the startup logs.

```powershell
docker compose up -d --build --force-recreate api web
docker compose ps -a
docker compose logs --tail=80 api
docker compose exec -T api alembic current
```

Keep backups outside Git. The API applies pending migrations on startup. The v0.6.0 release uses `0009_admin_audit`; the merged Activity and Notifications stage uses `0014_activity_notifications`, v0.7.0 uses `0015_activity_audience`, v0.8.0 uses `0016_personalized_discovery`, and v0.9.0 uses **`0017_rating_movie_index`**. Inspect the logs, run the tests below and confirm your real catalog is present. The new release expands the schema and features but does not bundle or overwrite your existing database. Perform destructive catalog and account tests only against a **separate QA volume**. Do not run `backend/ci/database_smoke.py` on a populated database.

Security requirements for deployment beyond localhost are documented in [Session security](docs/session-security.md). The default Compose configuration uses development credentials, HTTP cookies and trusted localhost frontend origins; it is not a production deployment configuration.

### Populate the catalog

The repository provides a curated Wikidata query using 60 IMDb title identifiers as lookup keys, without scraping IMDb. Internet access to Wikidata is required for a live fetch; no API key is needed for this step.

```sh
docker compose exec api python ingest_movies.py fetch --output /tmp/wikidata-films.csv --contact https://github.com/sShahriyaryG/cineatlas-web
docker compose exec api python ingest_movies.py import /tmp/wikidata-films.csv --dry-run --strict
```

Review the JSON report before deliberately applying the import:

```sh
docker compose exec api python ingest_movies.py import /tmp/wikidata-films.csv --strict
```

Optional TMDB enrichment adds missing synopses, poster URLs, runtimes and cast/crew. Before running it, obtain the appropriate developer credential and approved attribution logo as described in [Movie enrichment](docs/movie-enrichment.md). Use the same CSV containing `film` and `imdb` columns:

```sh
docker compose exec api python enrich_movies.py /tmp/wikidata-films.csv --limit 3 --dry-run
```

The CLI prompts for an API Read Access Token with hidden input. Review the result, preview the full catalog with `--dry-run`, and use `--apply` only when satisfied. Never commit the token or an enriched database snapshot. Live results depend on upstream data, network access and local records.

An optional legacy CSV importer is separate from this pipeline; `backend/import_legacy.py` imports original movie records from a supplied local legacy ZIP, not original accounts or password hashes. The original dataset is not required to run CineAtlas.

### Create an administrator

Register a normal account in the web application and promote it locally using:

```sh
docker compose exec api python create_admin.py YOUR_USERNAME
```

Sign out and back in to access **Admin Studio**. Administrators publish catalog edits directly and can appoint editors, who use **Editor Workspace** to submit movie/person proposals. Editors cannot approve their own work; admin accounts can review eligible proposals. Role checks are enforced on the server. Deletion and classification merging can be destructive; use a separate QA database for experiments. See [Admin Studio](docs/admin-management.md) and [Editor contributions](docs/editor-contributions.md).

## Historical catalog integration results

During v0.4 development, a local catalog enrichment run reported:

| Metric | Result |
| --- | ---: |
| Movies matched | 60 / 60 |
| Missing metadata fields filled | 120 |
| Person records created | 823 |
| Cast and crew relationships created | 1,041 |
| External movie identity links created | 120 |
| Reported enrichment issues | 0 |

These are historical integration results, not a bundled dataset, current catalog count, or benchmark. External responses may change. The enrichment process is repeatable without blindly duplicating existing records.

## Tests and CI

With Docker running:

```sh
docker compose exec api python -m pytest -q
docker compose exec web node --experimental-strip-types --test tests/*.test.mjs
docker compose exec web npm run build
docker compose exec api alembic current
```

The v0.9.0 checks cover a clean Python installation, backend and frontend regression suites, a production web build, a PostgreSQL 17 upgrade from the previous schema, keyboard navigation in Chromium, and the release image. The full-checkout frontend suite runs 71 tests. The frontend-only development image runs 70 and skips one cross-repository version check. The current Alembic head is **`0017_rating_movie_index`**.

GitHub Actions runs a Chromium community journey alongside backend tests (isolated SQLite), frontend tests/build, and PostgreSQL migration/API smoke checks against a disposable service database. The PostgreSQL smoke check covers migration/schema consistency, legacy genre backfill, catalog search, person filmographies, authentication/session revocation, private ratings and watchlists, as well as v0.6 metadata, contributions and administration. Tests do not need live provider access or private API credentials. Never point the smoke script at your normal application database. See [Continuous integration](docs/continuous-integration.md).

## Project structure

```text
.github/workflows/ci.yml       CI workflow
backend/
  app/                        API, models, auth, search, enrichment
  alembic/versions/           Database migrations
  data/wikidata_films.sparql   Curated source query
  ci/database_smoke.py        Disposable database integration checks
  tests/                     Backend regression tests
  ingest_movies.py            Wikidata extraction and import
  enrich_movies.py            Optional TMDB enrichment
  import_legacy.py            Legacy movie importer
  create_admin.py             Local admin provisioning
frontend/
  src/                        React pages, components and styles
  tests/                      Frontend logic tests
docs/                         Technical documentation
compose.yaml                  Local multi-container environment
```

## Working with Git on Windows

For an existing checkout, keep using the same project folder so Docker Compose finds your existing catalog volume. Start each feature from current main. Check the first command for local edits before switching branches.

```powershell
git status --short --branch
git switch main
git pull --ff-only origin main
git switch -c feat/my-next-change
```

After editing, review your changes with `git diff`, run the backend tests, frontend tests and build above, then stage the intended files. For new source files, use `git add <path>` first. Use `git add -p` to review tracked changes. Inspect `git diff --cached` before committing.

```powershell
git commit -m "Describe the change"
git push -u origin HEAD
```

Open a pull request to main. Check all five jobs, including the release image, before merging. After the merge, sync your local checkout and rebuild the services. For a database upgrade, follow the backup steps above first.

```powershell
git switch main
git pull --ff-only origin main
git fetch --prune origin
docker compose up -d --build
docker compose exec api alembic current
```

The optional Chromium check uses two disposable accounts, a temporary SQLite database and a production frontend build. Local instructions are in [Continuous integration](docs/continuous-integration.md).

## Technical documentation

- [Release history](CHANGELOG.md)
- [Movie ingestion](docs/data-ingestion.md) and [TMDB enrichment](docs/catalog-enrichment-v2.md)
- [Catalog data model](docs/catalog-model.md) and [structured metadata](docs/catalog-metadata.md)
- [Discovery directories](docs/discovery-directory.md) and [unified search](docs/unified-search.md)
- [Editor Workspace and contributions](docs/editor-contributions.md)
- [Admin Studio](docs/admin-management.md)
- [Community profiles](docs/community-profiles.md)
- [Social connections](docs/social-connections.md)
- [Community interactions](docs/community-interactions.md)
- [Activity and notifications](docs/activity-notifications.md)
- [Navigation, session isolation and security](docs/navigation-session.md)
- [Modern Cinematheque design system](docs/design-system.md)
- [Application shell and dashboard](docs/application-shell.md)
- [Continuous integration](docs/continuous-integration.md)

## Data sources and attribution

Wikidata structured data is available under CC0; see [Wikidata data access](https://www.wikidata.org/wiki/Wikidata:Data_access). TMDB data and artwork are subject to separate terms. This product uses the TMDB API but is not endorsed or certified by TMDB. The application provides attribution; supply the approved logo separately before using the live integration. See [TMDB attribution](https://www.themoviedb.org/about/logos-attribution) and [enrichment documentation](docs/movie-enrichment.md). The repository does not supply API credentials, enriched database snapshots, or downloaded movie artwork. Source-code access does not grant rights to third-party data.

## Limitations and future work

CineAtlas is a development/portfolio project, not a production-ready service or a complete implementation of the original university specification.

- Search uses SQL keyword/substring matching, not a dedicated full-text or fuzzy-search index. Larger catalogs may need indexing and query-performance work.
- Person profiles and filmographies reflect available catalog data. Enrichment is an optional explicit CLI operation; automated refresh schedules, guaranteed complete biographies and universal identity resolution are not implemented.
- Recommendations use private preferences, followed people, ratings and viewing history. Ranking currently runs over the local catalog on demand.
- Sessions are persistent and revocable, with server-side expiry (24 hours or 30 days with Remember me). Password recovery, email verification, two-factor authentication, security-event retention and comprehensive production security hardening remain future work. Public deployment requires HTTPS, secure cookies, explicit trusted origins and tested reverse-proxy configuration.
- Navigation context is in memory and scroll restoration is best-effort. Theme preferences are browser-local, not synchronized across devices.
- The Library contains watchlist, watched status, personal ratings, personal reviews and custom public/private collections. Profiles and collections are private by default. Member following, friendships and blocking are implemented; review reactions and threaded comments are implemented; opt-in activity feeds and database-backed in-app notifications are implemented; push delivery, retention and large-scale notification optimization remain future work. Admin audit is not an undo mechanism or tamper-proof record.
- CI does not replace browser end-to-end, comprehensive PostgreSQL, load or security testing. Dependency updates should pass a clean install and all five CI jobs. Configure branch protection and test the chosen hosting environment before a public launch.

## Roadmap

| Milestone | Focus |
| --- | --- |
| v0.5.0 | Application foundations, authentication and visual identity |
| v0.6.0 | The Cinema Archive: expanded metadata, enrichment, directories, unified search, Editor Workspace and Admin Studio |
| v0.7.0 | Profiles, personal collections and community features |
| v0.8.0 | Personalized recommendations and catalog synchronization |
| v0.9.0 | Production readiness, security, performance and accessibility |
| v1.0.0 | Complete movie-platform release |

[Detailed v1.0.0 release plan and acceptance checklist](docs/v1.0-release-plan.md)

v0.7.0 includes Community Profiles, Personal Collections, Social Connections, Community Interactions, Activity and Notifications, and Community Refinement. v0.8.0 adds personalized recommendations and Wikidata snapshot synchronization. v0.9.0 adds a release image, database readiness checks, dependency constraints, batch rating lookups and keyboard refinements. Next is v1.0.0, the complete movie-platform release. TV series are outside the v1.0 movie-platform scope; hosting and catalog expansion targets remain undecided.
