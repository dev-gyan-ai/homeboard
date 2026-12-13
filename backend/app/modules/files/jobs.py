"""Files background jobs: `"files.<verb>"` -> JobSpec. Merged by `app.modules.registry`.

Handlers call this module's service with the `organization_id` from the payload (system
functions, the documented exception to "TenantContext first")."""

from pydantic import BaseModel

from app.core.jobs import JobContext, JobSpec
from app.modules.files import service_media
from app.modules.files.schemas_media import GenerateMediaPayload


async def handle_generate_media(payload: BaseModel, ctx: JobContext) -> None:
    assert isinstance(payload, GenerateMediaPayload)  # noqa: S101
    await service_media.process_media(
        ctx.db, organization_id=payload.organization_id, file_id=payload.file_id
    )


JOBS: dict[str, JobSpec] = {
    "files.generate_media": JobSpec(GenerateMediaPayload, handle_generate_media),
}
