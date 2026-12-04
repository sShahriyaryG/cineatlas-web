# Wikidata catalog synchronization

Run these commands from your regular CineAtlas checkout after upgrading to `0016_personalized_discovery`. Sync is an operator-initiated backend CLI operation. No account credentials or TMDB token are required. Installing the release leaves the catalog as it is until an operator applies a snapshot.

## Fetch, preview, apply

Use the same file for preview and apply. The snapshot lives in the API container's temporary directory. To keep it across container rebuilds, copy it to your machine with `docker compose cp`.

```powershell
$snapshot = "/tmp/cineatlas-wikidata-$(Get-Date -Format 'yyyyMMdd-HHmmss').csv"
docker compose exec -T api python ingest_movies.py fetch --output $snapshot --contact https://github.com/sShahriyaryG/cineatlas-web
if ($LASTEXITCODE -ne 0) { throw 'Fetch failed.' }
docker compose exec -T api python ingest_movies.py sync $snapshot --dry-run
if ($LASTEXITCODE -ne 0) { throw 'Preview failed.' }
```

Check the proposed changes, then apply that exact snapshot:

```powershell
docker compose exec -T api python ingest_movies.py sync $snapshot --apply
if ($LASTEXITCODE -ne 0) { throw 'Sync failed.' }
docker compose exec -T api python ingest_movies.py sync $snapshot --dry-run
```

For offline use, supply a previously exported CSV with the columns `film,title,year,genres,runtime`. The legacy `import` command remains insert-only.

## Update rules

- A new Wikidata ID can create a film. A title/year collision with an existing catalog record or an ambiguous title/year within the input is reported for review. The sync never links two identities by title alone.
- For an existing Wikidata ID, reconcile runtime and genres. Preserve the local title and release year. A blank incoming field leaves the local value in place. Films absent from a snapshot remain in the catalog.
- Store the last accepted runtime and normalized genre keys per linked film. A previous import without a baseline may adopt an identical value or fill an empty field. A different populated local value is preserved. Later syncs update a field only while its local value still matches its recorded baseline. Explicit editorial overrides and existing field enrichment provenance take precedence, including intentional clears.
- Validate the input before applying changes. Conflicting rows for the same ID abort the batch. Identical duplicate rows are counted once. Apply uses a single transaction and the existing PostgreSQL catalog lock. Preview uses the same decision logic and makes no catalog writes.
- The report lists inserts, changes, adopted baselines and preserved fields. A film can count as both updated and conflicted when different fields have different outcomes. A repeated unchanged snapshot yields no further writes. A later repeat may still report a preserved conflict.

The bundled query covers the existing curated movie list. The separate TMDB enrichment commands handle additional metadata and credits. This release adds no background service or scheduled provider calls.
