# Milestone 3 Docker release

The release uses two Linux amd64 images. The frontend serves the UI and proxies
API requests to the backend on the Compose network. The backend runs FastAPI
and seeds the named volume from the repository's demo JSON on first startup.

| Archive | Loaded image tag |
| --- | --- |
| `frontend-m3.tar` | `bluebaboons/frontend:m3` |
| `backend-m3.tar` | `bluebaboons/backend:m3` |

## Load and run

Run from the assessed repository checkout. Put both downloaded archives in the
working directory or pass their paths to Docker.

```powershell
docker load --input frontend-m3.tar
docker load --input backend-m3.tar
docker compose -p bluebaboons-m3 -f docs/milestone3/compose.yaml up --wait --no-build --pull never
```

Open [the app](http://localhost:8000/ui/) or [the API docs](http://localhost:8000/docs).
The [project README](../../README.md) lists the demo roles, credentials, and
walkthrough. If port 8000 is already in use, set `$env:BLUEBABOONS_PORT = '8093'`
before startup and use that port in the browser.

Use `docker compose -p bluebaboons-m3 -f docs/milestone3/compose.yaml down`
to stop the release. The named volume preserves app data across restarts and
ordinary `down` / `up` cycles. Run one backend process per data volume.

## Build and export

Run from a clean checkout of the assessed commit. Both images record its full
SHA in the `org.opencontainers.image.revision` label.

```powershell
$revision = git rev-parse HEAD
docker build --platform linux/amd64 --build-arg VCS_REF=$revision -f docs/milestone3/frontend.Dockerfile -t bluebaboons/frontend:m3 .
docker build --platform linux/amd64 --build-arg VCS_REF=$revision -f docs/milestone3/backend.Dockerfile -t bluebaboons/backend:m3 .
docker save --output frontend-m3.tar bluebaboons/frontend:m3
docker save --output backend-m3.tar bluebaboons/backend:m3
```
