# Personalized discovery

## Using For You

Sign in, open **For You**, expand **Favorite genres**, select your genres and save. These choices belong to the current account. Use the existing Follow control on a catalog person's page to include that person in discovery. Watched history and ratings contribute automatically. Each suggestion includes a reason.

The dashboard previews four suggestions. For You shows up to eight per selection. **Show another selection** appears when more films qualify. Selections cover the available pool before wrapping. On an empty catalog, or after the member has watched or rated every film, the page displays an empty state.

## Ranking and privacy

1. Exclude every film the member has rated or marked watched. A watchlist entry alone keeps a film eligible.
2. Count genre signals for this member. A watched film with no rating adds one per genre. Ratings of 7–10 add the score minus five, ratings of 1–4 subtract five minus the score, and 5–6 contribute zero. A rated-and-watched film contributes once.
3. For each candidate, add genre affinities (each clamped to −6 through +6), six points per explicit favorite genre and ten per matching followed person. Multiple credits for one person on one film count once.
4. Sort by score. Break ties using movie ID, member ID and UTC date. New members get a rotating catalog selection. The same member and unchanged catalog get consistent pages within a UTC day.

The reason prioritizes a followed person, then a favorite genre, then positive viewing history. A fallback pick is labeled as a catalog discovery. Private inputs are read from the signed-in account. Existing profile and social feed visibility settings are independent.

## API and compatibility

| Method | Route | Response or request |
| --- | --- | --- |
| GET | `/api/me/recommendations?mix=0` | Existing array of movie objects, now with `recommendation_reason` and `recommendation_pages`. Zero-based mix, default zero. |
| GET | `/api/me/favorite-genres` | Catalog genres with stable ID, display name and the current member's selection. |
| PUT | `/api/me/favorite-genres` | Replace using `{"genre_ids":[1,3]}`. An empty array clears the choices. Unknown IDs reject the whole request. Up to 100 IDs per save. |

Migration `0016_personalized_discovery` adds `favorite_genres` and `wikidata_sync_state`. Existing ratings, watched marks and person follows work immediately. Explicit favorites start empty. Admin genre merges transfer the affected preferences and collapse duplicates. Account removal also clears favorites.

Ranking scans the local catalog on demand. v0.9.0 groups community rating aggregates for a whole selection into one query. A movie-side rating index supports this lookup. Ranking still scans the catalog, and latency at the eventual production catalog size needs separate measurement.
