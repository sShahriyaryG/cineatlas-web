# Release deployment and recovery

## Choose the intended database

| Workflow | Command family | Default address | Database |
| --- | --- | --- | --- |
| Your current Windows development checkout | `docker compose` | Web on localhost:5173, API on localhost:8000 | Your existing project’s PostgreSQL volume |
| Isolated release rehearsal | `docker compose --env-file .env.release-test -p cineatlas-release-test -f compose.release.yaml` | 127.0.0.1:8080 | A new PostgreSQL 17 volume for the rehearsal |
| Public deployment | Release Compose plus the hosting provider’s HTTPS reverse proxy | Your chosen HTTPS origin | A separate release volume or the equivalent operator-managed backup and restore plan |

The release image serves the compiled web application and API from one process. It starts as UID 10001, upgrades the database through Alembic, then starts Uvicorn. PostgreSQL is internal to the release stack. The default development ports and the release web port bind to loopback. Schedule an upgrade window for a large ratings table because index creation can delay writes during migration.

## Upgrade a current local catalog

Use the repository directory and Compose project that already contain your movies. Back up before starting the new API. For a strict cutover, pause writers with `docker compose stop api web` and leave the database running.

```powershell
docker compose up -d db
if ($LASTEXITCODE -ne 0) { throw 'Could not start PostgreSQL.' }
$dump = "cineatlas-before-v0.9.0-$(Get-Date -Format 'yyyyMMdd-HHmmss').dump"
New-Item -ItemType Directory -Force legacy -ErrorAction Stop | Out-Null
docker compose exec -T db pg_dump -U cineatlas -d cineatlas -Fc -f "/tmp/$dump"
if ($LASTEXITCODE -ne 0) { throw 'Backup failed.' }
docker compose exec -T db pg_restore -l "/tmp/$dump" | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Archive directory could not be read.' }
docker compose cp "db:/tmp/$dump" ".\legacy\$dump"
if ($LASTEXITCODE -ne 0) { throw 'Backup copy failed.' }
Get-Item ".\legacy\$dump" | Select-Object FullName, Length, LastWriteTime
```

For a restore drill, use the Windows copy you just saved. This creates a separate database in the existing PostgreSQL service, which requires free space for another copy of the catalog. Keep the backup private because it contains member and account data.

```powershell
$verifyDb = "cineatlas_verify_$(Get-Date -Format 'yyyyMMddHHmmss')"
docker compose cp ".\legacy\$dump" "db:/tmp/verify-$dump"
if ($LASTEXITCODE -ne 0) { throw 'Could not copy the host backup for verification.' }
docker compose exec -T db createdb -U cineatlas $verifyDb
if ($LASTEXITCODE -ne 0) { throw 'Could not create the verification database.' }
docker compose exec -T db pg_restore -U cineatlas -d $verifyDb --exit-on-error --no-owner --no-acl "/tmp/verify-$dump"
if ($LASTEXITCODE -ne 0) { throw 'Restore drill failed. Keep the backup and inspect the error.' }
docker compose exec -T db psql -U cineatlas -d $verifyDb -c "SELECT version_num FROM alembic_version; SELECT count(*) AS movies FROM movies;"
```

Confirm the restored revision and movie count agree with the source at backup time. Record the verification database name if you want to remove that copy later.

```powershell
docker compose up -d --build --force-recreate api web
if ($LASTEXITCODE -ne 0) { throw 'Rebuild failed.' }
docker compose ps -a
docker compose logs --tail=80 api
docker compose exec -T api alembic current
Invoke-RestMethod 'http://localhost:8000/api/ready'
```

Expect `0017_rating_movie_index (head)` and `status = ready`. Sign in with an existing user and inspect a familiar watchlist and rating. Preserve the pre-upgrade dump until the new version has passed acceptance.

## Rehearse the shipping image locally

Create the following file once per rehearsal project. Reuse it for future starts of that project. PostgreSQL uses its password at first initialization.

```powershell
if (!(Test-Path .env.release-test)) {
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    $bytes = New-Object byte[] 32
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    $dbSecret = [BitConverter]::ToString($bytes).Replace('-', '')
    @("DB_PASSWORD=$dbSecret", "CINEATLAS_WEB_ORIGINS=https://staging.example.org") |
        Set-Content -Encoding ascii .env.release-test
}
$release = @('--env-file', '.env.release-test', '-p', 'cineatlas-release-test', '-f', 'compose.release.yaml')
docker compose @release config --quiet
if ($LASTEXITCODE -ne 0) { throw 'Release configuration is invalid.' }
docker compose @release up -d --build --wait --wait-timeout 180
if ($LASTEXITCODE -ne 0) { docker compose @release logs --tail=80 app; throw 'Release stack failed to become ready.' }
docker compose @release ps
docker compose @release exec -T app python ci/release_smoke.py http://127.0.0.1:8000
if ($LASTEXITCODE -ne 0) { throw 'Release smoke test failed.' }
Invoke-RestMethod 'http://127.0.0.1:8080/api/ready'
docker compose @release stop
```

This checks local packaging and the published loopback port using a throwaway origin. For a signed-in staging exercise, set the actual HTTPS origin and connect through its TLS proxy. Keep the release settings file outside version control. Existing shell environment variables can override an env file, so use a separate PowerShell session for the rehearsal if development environment variables are already set.

## Configure a chosen host

1. Set DNS and provision the HTTPS reverse proxy on the deployment machine. Replace the example hostname with the actual public name. For example, a host-level Caddyfile can contain the following site block.

   ```caddyfile
   cinema.example.org {
       reverse_proxy 127.0.0.1:8080
   }
   ```

2. Set `DB_PASSWORD` through the host’s secret facility or a protected env file. Set `CINEATLAS_WEB_ORIGINS` to the canonical lowercase HTTPS origin, with no trailing slash. The release Compose file sets secure cookies. Standard port 443 is implicit. An explicit non-default port is supported.
3. Set `FORWARDED_ALLOW_IPS` to the exact trusted reverse proxy peer address as seen by Uvicorn. Docker networking may present the host proxy through a bridge address. The default is 127.0.0.1. The proxy must replace untrusted incoming forwarding headers. Keep the backend port private. Confirm that legitimate clients have distinct addresses for login rate limiting.
4. Start release Compose with the chosen project name and settings. Route traffic after readiness succeeds. Start a single application instance during migration. Take a dump before changing an existing release database.
5. On the HTTPS site, sign in, reload a deep link and sign out. Verify the session cookie has Secure, HttpOnly and SameSite=Strict, the browser uses the same origin for API calls, and profile, artwork and notifications load. Use the real browser Network panel for this check.
6. Schedule database backups, test recovery to a separate volume, and monitor readiness, failed logins, database capacity and disk usage. Choose retention and alert destinations for the actual host.

## Interpret health and recover

| Observation | Meaning and action |
| --- | --- |
| `GET /api/health` returns 200 | The API process answers. Check `/api/ready` before sending traffic. |
| `GET /api/ready` returns 503 | The database query failed or its Alembic revision differs from the code. Inspect database health, app logs and `alembic current`. |
| Container exits before serving | Check password, canonical HTTPS origin, trusted proxy settings and migration output. Display configuration validation with `config --quiet` to keep secrets out of logs. |
| App is ready, but browser login fails | Use the configured HTTPS hostname, confirm the Origin and cookie attributes, and inspect proxy routing. |
| Release must be rolled back | Pause writes and preserve a current dump. Restore the verified pre-upgrade dump into a separate database or release volume, run the matching v0.8.0 application against it, validate a known account and movie, then redirect traffic. Writes made after the backup need separate reconciliation. |

The migration adds a single index. Its Alembic downgrade removes that index. A downgrade does not recover user data. Keep the original database intact during a recovery rehearsal.
