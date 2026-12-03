# Community Profiles

First feature of v0.7.0 — The Cinema Community. The application version remains 0.6.0 until release preparation.

## Identity and privacy

An account's unique username and numeric ID remain unchanged. The optional display name (80 characters), existing bio (1000 characters), and avatar belong to the account, not to catalog people. Existing and newly registered accounts default to private. Owners can edit their own profile and explicitly choose public visibility. Public visibility exposes only the ID, username, display name, bio and sanitized avatar. The directory exposes only the first three fields, with literal case-insensitive search (minimum two characters), server pagination and no initial listing. Suspended accounts are excluded. A private, missing or suspended public-profile URL returns the same 404 response. Private profiles do not hide already-public reviews or their usernames. Public reviews link to a member profile only if it is currently public and active. Neither the directory nor profile APIs expose emails, password hashes, sessions, ratings or watchlists. Previously viewed or copied public information cannot be recalled by changing privacy settings.

## API

| Method | Path | Access |
| --- | --- | --- |
| GET | `/api/me/profile` | Owner, current session |
| PATCH | `/api/me/profile` | Owner, all three settings (`display_name`, `bio`, `profile_public`) |
| PUT | `/api/me/profile/avatar` | Owner, raw JPEG/PNG/WebP bytes, matching Content-Type |
| DELETE | `/api/me/profile/avatar` | Owner |
| GET | `/api/community/members?q=...&page=1&size=12` | Public, opt-in identities only |
| GET | `/api/community/members/{user_id}` | Public, active opt-in accounts only |

The existing `/api/auth/me` bio update remains compatible. Cookie-authenticated mutations require the current session ID and trusted Origin, just like existing account operations. Existing API no-store headers apply. Public member IDs have separate frontend routes (`/members/{id}`) from cinema catalog person IDs (`/people/{id}`). The account header opens `/profile` with account security retained in a dedicated section; Community opens `/community`. Editor/Admin navigation stays role-specific.

## Avatar storage

Pillow decodes actual file bytes rather than trusting filenames or MIME declarations. A streamed limit of 2 MiB applies even without Content-Length. JPEG, PNG and WebP are accepted if the decoded format matches the declared type, dimensions are at most 4096 pixels per side, and the image is single-frame. SVG, animation, external URLs and invalid images are rejected. The original image is never stored; EXIF orientation is applied and an aspect-preserving thumbnail is composited on a fresh 256×256 canvas, then encoded as JPEG without source metadata. Only this bounded image is stored in the user's deferred database column and serialized as a JPEG data URL on authorized profile requests. Replacing/removing it does not leave an application-managed orphan file. Existing backups may retain old data. No shared upload directory or additional Docker volume is needed.

## Migration and validation

`0010_community_profiles` adds `display_name`, `profile_public` (false by default), and nullable `avatar` columns to `users`. It preserves existing bio and account data. Revision 0001 now pins the original users table rather than deriving it from the evolving ORM model, so clean installations do not acquire the new columns before 0010. This does not re-run the already-applied revision on existing databases. Downgrading 0010 discards the new profile fields; do not downgrade as a substitute for a backup.

The profile tests cover privacy, input limits, owner-only settings, search pagination, suspension, safe image normalization, malformed and oversized upload rejection, review links and session-origin enforcement. The migration smoke check verifies a pre-0010 user. Browser acceptance and PostgreSQL CI remain required. Full abuse-rate limiting, profile content reporting/blocking, friendship visibility, custom collections, and activity feeds are later work. The directory deliberately omits avatars in search results to keep paginated responses small. A profile is a personal identity page, not yet a social activity page.
