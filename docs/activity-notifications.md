# Activity and notifications

Included in v0.7.0, The Cinema Community.

## User experience

- Authenticated members have a notification bell in the header. The notification center is `/notifications`; the feed is `/community/activity`. Both are reachable from Community; notification settings are also linked from My Profile.
- The bell, notification list and feed refresh every 30 seconds while the document is visible, and on focus/visibility changes. Notification management also refreshes the bell immediately. Requests use the existing session-scoped transport and are aborted on unmount or account change. A count failure is not displayed as zero.
- Notification list: all/unread filters, 12 rows per page, read/unread, dismiss and mark all visible as read. Notifications link to My Connections or the relevant film page (not an exact comment anchor).
- Feed: shared new reviews and latest public collection updates from accepted friends and followed members who explicitly include followers; no own activities or strangers. Review text and titles are never copied into previews. A spoiler marker identifies spoiler reviews. Collection titles are shown only for currently eligible public collections.
- No automatic sharing of watchlist, watched films, personal ratings, follows, friendships, or comments. No email, push, browser notifications or live sockets.

## Preferences

`GET/PATCH /api/me/activity/preferences` returns six booleans. Updates require the five original switches. Older clients may omit `include_followers` to preserve the saved audience. Missing preference rows imply the defaults below; old accounts do not require a backfill.

| Field | Default | Effect |
| --- | --- | --- |
| include_followers | false | expand the audience for shared reviews and collections from accepted friends to friends and followers |
| social | true | follows, friend requests, accepted friend requests |
| reactions | true | likes on the owner's reviews/comments (not dislikes) |
| comments | true | review comments and replies |
| share_reviews | false | new reviews published while the author has a public profile |
| share_collections | false | public collection creation, publication, details and membership changes while the owner has a public profile |

Turning a notification category off dismisses its previous notifications and suppresses future creation. Turning a sharing category off deletes that category's prior activity events. Re-enabling a category does not backfill old actions. New actions can generate events again subject to deduplication. Repeated identical like/follow requests do not create new rows. New friend-request/acceptance cycles reuse the old row and mark it unread. Reordering collection films does not publish an update. Collection updates coalesce to one latest event per collection.

## API

All routes below require a current authenticated account and use the application's existing no-store response policy. IDs and actions are checked by the server, not trusted from the UI.

- `GET /api/me/notifications?page=1&size=12&unread=false`: paginated visible notification objects (`id`, `kind`, `actor` username, `href`, `created_at`, `read`).
- `GET /api/me/notifications/count`: exact visible unread count, not a count of hidden or dismissed rows.
- `PATCH /api/me/notifications/{id}`: `{"action":"read"}`, `unread`, or `dismiss`; owner only, currently visible rows only.
- `POST /api/me/notifications/read-all`: mark currently visible unread rows read.
- `GET /api/me/activity?page=1&size=12`: paginated activity objects (`id`, `kind`, `actor`, `actor_id`, `title`, `href`, `spoiler`, `created_at`).
- `GET/PATCH /api/me/activity/preferences`: owner-only preferences; the five category switches are required and the audience switch is optional.

Page sizes are 1–50, pages 1–100000. Results are ordered newest first with ID tie-breakers. Authorization happens before totals and pagination. All notifications are private to the recipient. The actor username is included when an actual interaction was directed at the recipient, including likes from a private-profile account; private bio, avatar, email and user IDs are not included. Notification text is assembled from fixed event labels, never from review or comment text. Replies may notify the parent author and the review author when different, excluding self-notifications.

## Live authorization and deletion

An activity requires a current active public author, an accepted friendship or an active follow with author consent, the corresponding opt-in preference, no block, and still-visible content. Collections must still be public. Reviews must still be published. Private profiles hide previously shared activity on subsequent requests; returning a profile to public may restore earlier eligible activity unless the category was turned off or the content removed. Audience changes apply to existing eligible events on the next feed request. Following a member alone grants no feed access until the author includes followers. There is no historical event backfill on migration or opt-in.

Notifications are filtered by active actors, recipient preferences, bidirectional blocking, current relationship state, active visible review/comment/parent authors, and existing non-hidden/non-deleted content. Deleted parent placeholders do not grant access to blocked threads. A reaction notification is available only while its like exists. A canceled or declined request is no longer visible. Blocking directly dismisses existing pair notifications and removes follows/friendships; third-party notification visibility is checked against the entire discussion context. Previously seen public information cannot be recalled. Suspension temporarily removes affected content from these views; reactivation may restore eligible events. A guest cannot use either private endpoint.

Migration `0015_activity_audience` adds a false-by-default follower switch for existing and new accounts. Migration `0014_activity_notifications` adds `activity_preferences`, `notifications`, and `activity_events`. Event creation is in the originating mutation transaction under the existing catalog advisory lock. Unique notification keys prevent repeated follow/like spam, and nullable foreign keys to review/comment/collection subjects support cascaded cleanup. Explicit cleanup also covers the SQLite test fixture. Disabling a sharing category or making a collection private removes its event. Existing interactions, reports, reviews, lists and relationships remain unchanged. Downgrade drops only the new feature tables and loses notification/preferences/activity data.

## Verification and limitations

The migrated-schema smoke script stages a legacy comment before migration 0014, verifies its preservation, checks empty event tables, tests social/review notifications, unread count, read-all, opt-in activity, blocking and cleanup. The focused backend tests cover ownership, authorization, privacy, categories, pagination, deduplication and deletion. Frontend logic tests cover routes, fixed messages, query parameters, and internal navigation destinations. A mixed-author feed test checks totals and page boundaries as a friendship moves from pending to accepted to removed. The Chromium check exercises the audience selector, unread count and keyboard focus when a notification is read on a second device. PostgreSQL CI checks upgrades from prior revisions.

At the current portfolio scale the server filters candidate notification and activity histories before returning pages. This performs per-event live validation and can become expensive for large histories; SQL-level filtering/counting, bounded retention, batching, cursor pagination and rate limiting should be evaluated during production hardening. Friend request cycles reuse a single row but are not rate-limited by this feature. Polling is not real-time push. The feed does not display film poster thumbnails, individual membership diffs, historical snapshots or comment text; it links to current content. Notification links open films, not specific discussion threads. No production delivery infrastructure is required.
