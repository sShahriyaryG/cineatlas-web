# Personal Collections

## Behavior

My Library retains the original Watchlist and My ratings pages. Watched and Collections are separate destinations. Saving a rating marks that film as watched in the same transaction. An existing mark keeps its original timestamp. Unmarking it leaves the score in place. The upgrade preserves historical ratings without generating watched entries. Watchlist and custom-list membership remain separate. A watched mark records when the mark was added, not an asserted viewing date. Watchlist filtering and removal use the existing API; old watchlist entries have no recorded addition date.

Each account can create up to 100 collections, each with up to 500 distinct films. Titles are required (1–100 characters) and descriptions are optional (up to 1,000 characters). Duplicate titles are allowed; identity is the database ID. All new lists default to private unless explicitly published. Cards derive up to four cover images from the earliest films in manual collection order with available posters. Missing covers have a fallback. Manual order is editable with up/down buttons in the unfiltered Collection order view. Search by title, exact release year, title order, newest year, most recently added, and community rating use server pagination (24 per page by default). Watchlist search and sorting remain client-side. Ratings and recommendations retain their existing semantics.

## Privacy and permissions

Authenticated owners manage their own lists and watched status. Other users cannot read or change private list details via owner endpoints, even if a list is public. Guests and authenticated users may read public lists only when the list is public AND its owner has an active public profile. Profile suspension or changing either visibility flag removes public access on subsequent requests. Previously viewed information cannot be recalled. Public APIs expose collection title, description, owner ID, covers and public catalog metadata, not private personal scores, watchlist or watched status. Rating sort uses the aggregate community rating. Public profile pages link to public collections. There is no global public collection search, sharing permission hierarchy or collaborative editing.

## Schema and migration

`0011_personal_collections` adds `watched_films`, `collections`, `collection_films`. The existing `watchlist` table and its endpoints are unchanged: no destructive migration or backfill is required. Composite primary keys enforce membership uniqueness. Foreign keys cascade on movie/account/collection deletion. Admin and legacy catalog deletion paths also explicitly clean list/watched rows for SQLite tests. Owner list deletion requires exact `DELETE` confirmation and removes only membership records and that list. PostgreSQL transactions acquire the existing catalog advisory lock then the owner row lock to serialize concurrent collection mutations. This intentionally prioritizes consistency over parallel writes at the current development scale. Downgrading 0011 drops the three new tables and discards their data; it does not revert watchlist or ratings.

## API

All paths below start with `/api`. Private endpoints require the existing authenticated session or bearer credential and cookie Origin protections for mutations.

| Method | Path | Purpose |
|---|---|---|
| GET / POST | `/me/collections` | List or create own collections |
| GET / PATCH / DELETE | `/me/collections/{id}` | View, replace editable fields, delete (`?confirmation=DELETE`) |
| GET | `/me/collections/{id}/films` | Owner film page |
| PUT / DELETE | `/me/collections/{id}/films/{movie_id}` | Idempotent membership changes |
| PATCH | `/me/collections/{id}/films/{movie_id}/position` | Move up/down (`direction`) |
| GET | `/me/watched` | Private watched film page |
| PUT / DELETE | `/me/watched/{movie_id}` | Mark/unmark watched |
| GET | `/me/library/films/{movie_id}` | Own watched status and custom memberships |
| GET | `/community/members/{user_id}/collections` | Eligible public collection cards |
| GET | `/community/collections/{id}` | Public list summary |
| GET | `/community/collections/{id}/films` | Public film page |

List create/update accept `title`, `description`, `is_public`; PATCH replaces all editable settings (send all three). Film-page query parameters: `q`, `year`, `sort` (`position`, `title`, `year`, `added`, `rating`), `page`, `size` (1–48). `position` on watched uses latest marked first. Summary and member requests use the existing API-wide no-store policy. Public and owner browser routes are separate: `/collections/{id}` versus `/library/collections/{id}`.

## Verification

Run backend pytest, frontend Node tests and TypeScript/Vite build. Run migration/API smoke only on an empty disposable database. Verify an existing watchlist survives upgrade, two independent accounts cannot modify each other's lists, a public list disappears when either privacy setting is disabled or the owner is suspended, and collection deletion leaves films, ratings and other lists intact. Perform destructive acceptance checks only in the QA database. Verify mobile and both themes. The regression suite checks that re-rating preserves the original watched timestamp and ordering. The Chromium journey checks the watched control after a rating. Member blocking is covered by the social tests. Collection reporting, collaborative lists and bulk import remain future work.
