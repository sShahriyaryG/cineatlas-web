# CineAtlas v0.6 — Admin Studio (regenerated patch)

This patch is a **new reconstruction** created from the uploaded source archive at `2793eb79dc8859d1d982213e9d54cbe00f61ac61`. It is not byte-for-byte identical to any previously provided ZIP. The patch adds a direct administration interface around existing editorial metadata helpers.

## Storage and migration

`0009_admin_audit` adds `admin_audit`, storing the administrator's identity, entity, action, target, time, label and JSON details. It does not modify existing movie, member, proposal or report data. Back up PostgreSQL before applying it. Application startup applies migrations; the real database must never be used for destructive QA.

Admin audit records are application-generated and start at migration 0009. They are not tamper-proof, a backup, or a reversible undo log. Database imports and direct SQL operations do not automatically generate audit records.

## Admin interface

Seven sections: Overview, Catalog, Classifications, Editor proposals, Members, Reports, Audit history. Search-driven catalog and classification selection avoid large initial catalogs. The full editor movie/person form is shared between direct publication and editorial drafts. Direct publication enforces the same core/metadata/credit validation, including stable credit identity and snapshot conflict detection.

New records display their proposed values without an empty original-value column. Existing record changes display before/after. Reports and audit history are server-paginated (five per page) with a single expanded entry at a time. Editor proposals continue to use the existing unified history endpoint.

## Role-specific navigation

Editors see **Editor Workspace** and submit catalog proposals. Administrators see **Admin Studio** as their sole management navigation destination, where they can publish changes directly and review all submitted proposals. This removes duplicate workspace navigation for administrators without altering backend authorization or contribution history.

For compatibility with earlier releases, the `/editor` URL remains directly accessible to an authorized administrator solely as a legacy access path for any existing admin-authored editorial drafts and proposals. The link is not shown in administrator navigation. No draft, proposal, or published record is deleted or migrated by this change.

## New endpoints (all require admin authentication)

- `GET /api/admin/overview`
- `POST /api/admin/catalog/{movie|person}`; body `{"changes":{"core":{},"metadata":{},"credits":[]}}`
- `PATCH /api/admin/catalog/{movie|person}/{id}`; body `{"baseline":<current snapshot>,"changes":<partial changes>}`; obtain baseline via `/api/editor/catalog/{entity}/{id}`
- `DELETE /api/admin/catalog/{movie|person}/{id}?confirmation=DELETE`
- `GET /api/admin/classifications/{genres|countries|languages|tags}?q=&page=1&size=6`
- `POST /api/admin/classifications/{category}` with name and optional code
- `PATCH /api/admin/classifications/{category}/{id}` with name and optional code
- `DELETE /api/admin/classifications/{category}/{id}?confirmation=DELETE` (unused only)
- `POST /api/admin/classifications/{category}/{id}/merge` with `{"target_id":42,"confirmation":"MERGE"}`
- `GET /api/admin/members?q=&status=all&page=1&size=6`
- `PATCH /api/admin/members/{id}/state` with `{"active":false}` or true
- `DELETE /api/admin/members/{id}?confirmation=DELETE` (suspended eligible non-admin members only)
- `GET /api/admin/report-history?status=all&page=1&size=5`
- `GET /api/admin/audit?q=&action=&page=1&size=5`

Earlier member role, report decision, review endpoints remain active. Administrative decisions are audited where integrated. Admins cannot suspend, demote, or remove other administrators through this web interface; members associated with legacy historic proposals/reports or reported reviews cannot be hard-deleted.

## Classification merge semantics

Merging preserves the destination ID, deduplicates join rows and reassigns relationships for film genres, film languages and language kinds, film/person country associations, certifications and tags. A source and destination having two different nonempty codes cannot be merged. Deleting an in-use classification is prohibited. The system does not create permanent aliases or redirects for merged labels, and classification codes are not externally verified. Exercise these operations on synthetic QA records.

## Data deletion

Movie deletion archives earlier synopsis proposals and reports in its audit details and deletes associated reviews, ratings and watchlist records. Existing structured contributions retain identifiers, their snapshots and their history. Person deletion removes connected film credits and person metadata. Deletion cannot be reversed by downgrading Alembic.

## Tests

Run from the repository root:

```powershell
docker compose exec api alembic current
docker compose exec api pytest -q
docker compose exec web node --experimental-strip-types --test tests/*.test.mjs
docker compose exec web npm run build
```

Use the separate `cineatlas-editor-qa` Compose project for creation, merging, suspension and deletion tests. Do **not** run `docker compose down -v` on either environment.

## Known limits

The complete production build and PostgreSQL concurrency behavior require local verification; this reconstructed patch is not guaranteed to match an older patch generated in another session. Test and review before committing or merging. Old mutation endpoints are retained for backwards compatibility and are not uniformly represented in the new direct-catalog audit interface.
