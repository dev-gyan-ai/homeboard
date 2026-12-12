"""Builder-side lead form settings routes (S1-007 fills this file).

Included by `app.modules.leads.router` before the `/leads...` routes; uses `/lead-forms/...`
paths. The public hosted form lives in `public_router.py` (S1-006)."""

from fastapi import APIRouter

router = APIRouter(tags=["leads"])
