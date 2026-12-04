# Community interactions

The fourth v0.7 development feature extends the existing movie reviews, library, blocking and moderation architecture. Application version remains 0.6.0 until release preparation.

## Behavior

- A signed-in member can like or dislike a review or comment by another member. A reaction is a single relationship; sending the same API value twice is idempotent. Clicking a selected reaction in the UI sends `none`; changing it replaces the previous value. Movie ratings remain independent.
- Comments allow 1–3,000 trimmed characters and an optional spoiler flag. Replies belong to a top-level comment in the same review. Replies to replies, deleted comments and hidden comments are rejected.
- Authors can edit their own visible reviews and comments. A review with a pending legacy report cannot be edited until moderation; hidden reviews cannot be edited to bypass moderation. Existing review reports use the legacy live-review reference rather than a historical text snapshot.
- Deleting a comment clears its text and reactions and displays an anonymous deleted-comment placeholder, keeping replies. The author ID may be retained internally until account removal. Deleting a review also deletes its discussion and reactions; if any review or comment report exists, ordinary review deletion returns 409 to preserve moderation history. Catalog administrators can delete a film through Admin Studio, which archives associated comment reports in the administrative audit and cleans up interaction rows. Account removal is refused for historical comment report references; otherwise comments on other members' reviews become anonymized placeholders.
- Reviews can be sorted newest, oldest, most liked or most discussed. Counts are based on visible comments and active, visible reactors. `My reviews` in My Library shows paginated own reviews, including a moderation label for hidden content, film links and editing/deletion controls where applicable.
- Spoiler-marked review titles and bodies, and spoiler-marked comment bodies, are concealed by the browser until explicitly revealed. Spoiler flags are not access control: the underlying public API returns the text. A reply is responsible for its own spoiler flag.

## Privacy and moderation

Signed-in reads and writes honor the existing bidirectional block predicate. A blocked review is unavailable, including its discussion. A blocked or moderator-hidden top-level comment suppresses its reply thread. Reaction counts exclude blocked and suspended reactors for signed-in viewers; pre-existing reactions are retained and can become visible after unblocking/reactivation. Public content remains accessible to guests. Private profiles do not make published content private. New interactions require an active session; mutation handlers share the existing PostgreSQL advisory lock with social/catalog administration and recheck account activity.

Admin Studio's Reports panel has a content-type selector (Reviews/Comments) and the existing status filter. Comment reports retain a snapshot of the reported body and reject duplicate pending reports from the same reporter. Hide and dismiss decisions are administrator-only, transactional and audited. Hidden comments remain retained for moderation, and their public subtree is unavailable. The overview includes both report types. Legacy review-report endpoints and response shape are retained. Blocking a private review author is supported by the existing review block endpoint; direct comment-author blocking and comment-specific member discovery are not added.

## API

All paths below are relative to `/api`. Existing `GET /movies/{id}/reviews` returns an array with added `own`, `hidden`, `likes`, `dislikes`, `my_reaction` and `comment_count` fields; `sort=recent|oldest|liked|discussed` is optional. Public endpoints accept optional authentication and do not silently downgrade invalid explicit credentials to guests.

| Method and path | Behavior |
|---|---|
| `PATCH /reviews/{id}` | Owner edit with title, body, spoiler |
| `PUT /reviews/{id}/reaction` | Set `{value: like\|dislike\|none}` |
| `GET /me/reviews?page=1&size=10` | Owner paginated reviews, movie id/title |
| `GET /reviews/{id}/comments?page=1&size=10` | Visible top-level page, each with replies |
| `POST /reviews/{id}/comments` | Body, spoiler, optional parent_id |
| `PATCH /comments/{id}` | Owner edit body and spoiler |
| `DELETE /comments/{id}` | Owner removes text/reactions, preserves replies |
| `PUT /comments/{id}/reaction` | Set a single reaction |
| `POST /comments/{id}/reports` | Report reason, 5–1,000 characters |
| `GET /admin/comment-report-history` | Administrator status/page/size filter |
| `POST /admin/comment-reports/{id}/{decision}` | Administrator hidden/dismissed |

## Schema and upgrade

Revision `0013_community_interactions` follows `0012_social_connections`. Adds `review_reactions`, `review_comments`, `comment_reactions`, and `comment_reports` with foreign keys, composite reaction keys, checks and indexes. Existing reviews, including the original spoiler flag, and existing reports are unchanged. The migration downgrade drops the four new tables and is destructive to interaction data. Back up PostgreSQL before upgrading; do not delete volumes or run the CI smoke against a populated database.

## Testing and limits

The test suite includes interaction transitions, ownership, depth restrictions, report snapshots, block boundaries, moderation, preservation and cleanup; migration smoke inserts a legacy review/report before upgrading and exercises the new schema. Frontend logic tests cover toggling reactions, reply eligibility and Library navigation. Run full backend tests, frontend logic tests and production build in Docker; run all three CI jobs before merge. Browser QA should use the separate QA database.

Notifications, activity feeds, real-time updates, global review search, direct comment-author blocking, review edit timestamps and production-grade rate limits are deferred. Public review lists preserve the legacy unpaginated array; comment pages paginate root comments in memory and include their replies. Query and reply fan-out optimization is future production work. Existing legacy review reports do not store snapshots; the pending-edit guard preserves their content during moderation. No automatic spoiler detection or moderation rollback is provided.
