# Social connections (v0.7 development)

Social relationships are independent of profile visibility, personal collections and ratings. The API version remains 0.6.0 until the v0.7 release. Migration `0012_social_connections` adds four relationship tables and two user preferences, with no backfill of relationships and no changes to existing profile or library records.

## User experience

Community remains a search-driven public-member directory. Signed-in users can open **My connections** (`/community/connections`) from Community or My Profile. The page has paginated Friends, Incoming requests, Sent requests, Followers, Following, Cinema professionals and Blocked members lists. Its connection privacy form controls incoming friend requests and public relationship-list participation. Public member profiles show permitted counts/list links and relationship actions. Catalog-person details have an independent Follow person button. A signed-in member can block a published review's author directly from the review, even if the author's profile is private; the review response need not expose a private account ID.

## Relationship and privacy rules

- Following is one-way and idempotent. A private-profile account can follow an active public member; the recipient can see the follower's username in their own connection list. A follow does not create friendship, or reveal private content.
- Friendship uses a single canonical unordered pair. Both participants must have active public profiles when sending/accepting a request. The recipient must allow incoming requests at creation time. Only the recipient may accept or decline, only the sender may cancel, and either friend may remove an accepted friendship. A crossed request is rejected rather than silently accepting it. Disabling new requests does not cancel an existing request. A private profile change or suspension makes new/accept actions unavailable but preserves existing relationships, which can still be removed.
- Profiles and public lists are separate opt-ins. New and existing users have `relationships_public=false`, `allow_friend_requests=true` (requests only available on a public profile). Public counts and lists show **only** active public members who have both opted into public relationship lists, and exclude peers blocked in either direction by the signed-in viewer. They are counts of publicly visible connections, not total connections. Owners can see their complete connection lists, including unavailable accounts so stale relationships can be removed. Private peers' display names are not returned; suspended peers are labeled unavailable. Pending requests, blocks and followed catalog people are never public.
- A block removes both follows and any pending or accepted friendship between the pair. Unblocking does not recreate them. Direct member blocking requires a discoverable target, an existing relationship or an existing block owned by the caller. A separate review-author block endpoint allows blocking a visible published reviewer without guessing private account IDs. Unfollow and unblock are idempotent, including nonexistent target IDs.
- For signed-in viewers, blocks in either direction exclude affected profiles from member search, deny direct public profile and public collection access (including film-content endpoints), and filter public movie review lists and public relationship lists. Invalid explicit credentials return 401 rather than falling back to guest access. Guest public content remains public, including published reviews. Previously loaded content cannot be recalled. Reporting remains available via the existing moderation API; blocking is not moderation, deletion or a restriction on administrator access.
- Following a catalog person is private, requires authentication and does not create a user relationship or a notification. Account deletion and catalog-person deletion clean up their corresponding relationships. Suspension preserves relationships but prevents new connections or accepting requests with the suspended member.

## API contracts

All paths below are under `/api`. Existing browser session/Origin and explicit bearer protections apply. Mutations use a JSON body unless noted.

| Method | Path | Purpose |
|---|---|---|
| GET / PATCH | `/me/social/preferences` | Owner preferences `{allow_friend_requests, relationships_public}` |
| GET | `/me/social/lists/{kind}` | Owner-only paginated list: `followers`, `following`, `friends`, `incoming`, `outgoing`, `blocked`, `people` |
| GET | `/community/members/{id}/social` | Eligible public profile counts (or null); viewer's relationship state (or null for guests) |
| GET | `/community/members/{id}/social/{kind}` | Eligible public `followers`, `following` or `friends` list |
| POST | `/me/social/members/{id}` | `{action}`: `follow`, `unfollow`, `request`, `accept`, `decline`, `cancel`, `remove`, `block`, `unblock` |
| POST | `/me/social/reviews/{id}/block` | Block an eligible published review author; no request body |
| GET / PUT / DELETE | `/me/social/people/{id}` | Read, add or remove a catalog-person follow |

List responses contain `items`, `total`, `page`, `size`; page size defaults to 12, max 48. Member rows have `id`, `username`, `display_name`, `available`; catalog-person rows have `id`, `name`. Missing/unavailable public content returns 404; prohibited new friend requests return 403; self-relationships return 422; invalid request transitions return 409. Successful member mutations return `{ok:true}`. Person-follow endpoints return `{following:boolean}`.

## Data model and concurrency

- `user_follows`: composite key `(follower_id, followed_id)` and non-self constraint.
- `friendships`: composite key `(low_id, high_id)`, `low_id < high_id`, requester belongs to the pair, status `pending` or `accepted`.
- `person_follows`: composite key `(user_id, person_id)`.
- `user_blocks`: composite key `(blocker_id, blocked_id)` and non-self constraint.
- All four tables have timestamps, cascading foreign keys and indexes on the second key. `users` adds two non-null Boolean preferences.

Social mutations take the existing PostgreSQL catalog advisory lock and account row locks in ID order. Profile privacy changes and relevant administration operations share the catalog lock. This deliberately conservative serialization fits current local scale but is not a high-throughput social architecture. Admin cleanup is explicit as well as enforced by PostgreSQL foreign keys. `0012` downgrade removes social data and preferences, not previous profile/library content; back up before migrations. Do not downgrade the normal database merely to test.

## Verification and limitations

Backend tests cover transitions, duplicate/self checks, privacy, cross-account isolation, blocking, private-ID probing, published review-author blocking, catalog-person follows, suspension and cleanup. Frontend logic tests cover action selection, private/public list paths and the dedicated route. The migrated-schema smoke script exercises 0012 and preserves preexisting watched, collection and watchlist records; run only on a fresh disposable database. Use the normal Docker test and build commands and the three CI jobs. Manual checks require separate QA accounts/volume.

No real-time notifications, activity feed, messaging, mutual-friend recommendations, relationship-based private content permissions, profile reporting or production-grade rate limits are introduced here. Existing public reviews can still be viewed by guests; blocking cannot erase already-public material or prevent access through a separate guest identity. Public lists do not reveal private connections, but actual relationship participants can see their own relationships. Activity and interaction features must reuse `social_access` predicates and perform their own authorization checks.
