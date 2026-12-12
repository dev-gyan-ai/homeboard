# 0001: Local S3 stand-in after MinIO Community Edition retirement

| Field | Value |
|---|---|
| Status | accepted |
| Date | 2026-12-11 (proposed and accepted) |
| Author | cto-architect |
| Related tickets | S0-003 (local Docker stack); later the files module (M8) |

## Context
`tech-stack.md` §6 names `minio` as the local stand-in for Cloudflare R2. Since October 2025 MinIO no longer publishes free Community Edition Docker images or binaries, and the upstream repository has since been archived (source-only, unmaintained). The `minio/minio` images on Docker Hub/Quay can no longer be relied on to pull. Production is unaffected: production uses Cloudflare R2, and our code only talks the S3 API through boto3, with the endpoint configured through `S3_ENDPOINT_URL`. The question is only which container plays R2 on a developer box and in CI.

Requirements for the stand-in: S3 API with presigned PUT/GET (the browser uploads directly), CORS for `http://localhost:5173`, a persistent named volume, a free image we can pull without an account, and ideally a web console (S0-003 AC3 asks for "the MinIO console").

## Options considered
1. **Chainguard's free MinIO image (`cgr.dev/chainguard/minio:latest`)**: a drop-in (same server, same console, same env vars), so S0-003's acceptance criteria stay as written. Cons: the free tier only offers the `latest` tag (we can't pin a version); it is built from an archived upstream (no new fixes, acceptable because it runs only locally and binds to 127.0.0.1); the image has no shell, so the compose healthcheck needs a static busybox added (see S0-003).
2. **SeaweedFS (`chrislusf/seaweedfs`, S3 gateway)**: Apache-2.0 and actively maintained. Cons: a different server to learn and set up (S3 identity config file, CORS flags); no MinIO-style console (only the filer UI), so S0-003 AC1/AC3 wording would need a product-manager change; we would need to confirm its presigned URL and CORS behavior.
3. **Pin the last community MinIO image from a mirror**: zero change, but the pull may fail at any time, and third-party mirrors are a supply-chain risk.
4. **LocalStack / Adobe S3Mock**: S3Mock has no console and is test-only; LocalStack's community image now needs an account token. Rejected.

## Decision
Use option 1 (Chainguard's free MinIO image) for the local `minio` service now. Keep the compose service name `minio` and all app configuration generic (`S3_*` variables), so moving to option 2 later changes only the `minio` block in `docker-compose.yml` and the console URL in the README, not application code. If the Chainguard image stops being available or fails the S0-003 spike (presigned PUT from `http://localhost:5173` with CORS), fall back to option 2 through a follow-up decision record.

## Consequences
- S0-003 can proceed with its acceptance criteria unchanged.
- The local S3 server isn't version-pinned. A surprise behavior change is possible but low impact (local only); `make smoke` will catch a broken put/get.
- `tech-stack.md` §6, `minio` row: once accepted, add "(image: `cgr.dev/chainguard/minio`, since upstream MinIO CE is retired; SeaweedFS is the fallback)".
