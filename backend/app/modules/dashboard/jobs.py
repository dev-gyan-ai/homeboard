"""Dashboard background jobs: `"dashboard.<verb>"` -> JobSpec. Merged by `app.modules.registry`.

Handlers call this module's service with the `organization_id` from the payload (system
functions, the documented exception to "TenantContext first")."""

from app.core.jobs import JobSpec

JOBS: dict[str, JobSpec] = {}
