# Changelog

Notable CineAtlas development milestones are documented here. CineAtlas is a **development and portfolio project**, not a production deployment. Release entries summarize implemented functionality; they do not imply that every dataset is bundled or that future roadmap features are available.

## v0.9.0 — Release Readiness

- Package the compiled React frontend and FastAPI API in a non-root release image. A separate Compose configuration binds the application to loopback for an operator-selected TLS reverse proxy. Local development continues to use the web and API services.
- Add database-aware readiness, validate release settings at startup, and apply explicit caching and browser response headers. Production starts from Alembic migrations.
- Constrain the Python 3.12 Linux dependency resolution across Docker and CI, including the FastAPI/OpenTelemetry pairing fixed in v0.8.0. Pin the browser test driver independently.
- Batch community rating summaries for watchlists and recommendations. Alembic revision `0017_rating_movie_index` adds an index on `ratings.movie_id`.
- Use a native sign-in dialog, announce request errors, and preserve keyboard focus and selection announcements when paging through For You.
- Add a release-image CI job and extend PostgreSQL, Chromium and backend tests. Document upgrades, restore verification, staging, deployment and recovery.

## v0.8.0 — Personalized Discovery and Catalog Sync

- For You and the signed-in dashboard use watched history, ratings, favorite genres and followed cinema professionals. Each For You card shows a reason. Members can browse successive groups of eligible films.
- Favorite genres are private, editable and preserved across sessions. Rated and watched films are excluded. Existing API clients can keep requesting the movie array.
- The Wikidata CLI previews and applies catalog changes from a saved snapshot, records accepted field values, preserves manual changes, and reports identity conflicts. The original insert-only import and optional TMDB pipelines remain available.
- Upgrade from Alembic revision `0015_activity_audience` to `0016_personalized_discovery`. Existing catalog and community data stay in place.
- Added backend regression tests and expanded the PostgreSQL and Chromium journeys to cover discovery and sync.

## v0.7.0 — The Cinema Community

- Member profiles, avatars and privacy settings, custom public/private collections, watched status, member follows, friendships, blocking and catalog-person follows.
- Review and comment reactions, spoiler controls, discussion moderation, activity feeds and private notifications with unread counts.
- Sharing remains opt-in per category. Accepted friends are the default audience. The author can include followers or withdraw that access for existing events.
- Rating a film also marks it watched. Existing watched marks keep their timestamps. Older ratings are preserved without adding historical watched entries.
- Member and collection pages return to the preceding in-app page. Member searches survive a visit to a profile and clear on account change. Background feed refreshes preserve focus on surviving rows.
- Upgrade from the activity stage to Alembic head `0015_activity_audience`. Existing sharing choices are retained and follower access is opt-in. Regression coverage includes audience filtering before pagination and preserving watched order after re-rating. The Chromium check runs against a disposable database and covers notification focus and account changes without a reload.

## v0.6.0 — The Cinema Archive

### Added

- **Expanded catalog metadata (`0006_catalog_metadata`):** structured movie original/alternative titles, language roles, production countries, release information, age certifications, tags, soundtracks, quotations and trailers; enhanced person details, nationalities, aliases and additional crew roles. Manual override markers help protect editorial changes from subsequent enrichment.
- **Second-generation enrichment (`0007_person_enrichment`):** optional explicit TMDB-assisted enrichment for linked movies and credited people, with provenance and conservative missing-field handling; no live provider calls required for application startup or tests.
- **Discovery directories:** separate browseable film, person, genre, country, language and tag indexes with linked classification and profile pages.
- **Unified search:** grouped movie/person search and more precise multi-dimensional discovery filters, with navigable results and pagination.
- **Editor Workspace (`0008_contributions`):** structured movie and person draft/submission/review workflow, conflict checks, credit editing and combined history with earlier synopsis suggestions.
- **Admin Studio (`0009_admin_audit`):** direct catalog publication and deletion, classification creation/merge/reassignment, member role and suspension controls, report moderation, editorial review and persistent administrative audit history.
- **Role-specific navigation:** editors see Editor Workspace; administrators see Admin Studio. Legacy direct `/editor` access remains for authorized administrators with older editorial work.

### Changed

- Replaced large default management lists with search-driven record finders and compact histories.
- Added explicit destructive-action confirmations, stale-edit conflict handling, relationship-preserving classification merges and stricter account-management safeguards.
- Kept legacy catalog, synopsis-proposal and source-import compatibility where documented, rather than silently discarding historical data.

### Verification and compatibility

- During the final Admin Studio acceptance cycle, the project reported 119 backend and 53 frontend logic tests, plus 40 manual acceptance checks. The release preparation adds version synchronization regression coverage; use the current CI results as the release gate.
- CI uses isolated SQLite tests, frontend TypeScript/Vite builds and a disposable PostgreSQL 17 migration/API smoke test. Tests are not run against a populated personal database.
- Database head: `0009_admin_audit`. Existing database volumes must be preserved and backed up before upgrades.
- No new credentials are required for core application functionality. Optional enrichment still requires approved upstream access and attribution.
- Known limitations: the admin audit is not an undo log, classification merges do not retain old-label aliases, some accounts with protected legacy relationships cannot be hard-deleted, and automated enrichment scheduling is not included.

## v0.5.0 — The New CineAtlas

- Added the personalized application shell, refreshed Modern Cinematheque design system, Light/Dark/System modes, responsive navigation and improved session-aware routing.
- Strengthened authentication with persistent revocable sessions, HttpOnly cookies, password change, rate limiting and security-event records (`0005_session_security`).
- Introduced personal watchlist/rating experiences and groundwork for later discovery and editorial upgrades.

## Earlier development

- Initial normalized movie catalog, Wikidata ingestion, optional TMDB enrichment, genre/credit relations, user accounts, ratings and reviews established the foundation for the v0.5 and v0.6 milestones.
