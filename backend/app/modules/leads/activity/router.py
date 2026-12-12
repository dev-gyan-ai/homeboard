"""Lead activity and follow-up routes (S1-005 fills this file).

Included by `app.modules.leads.router` before the `/leads...` routes. Sub-resources use their own
top-level paths (`/lead-activities/{id}`, `/lead-follow-ups/{id}`)."""

from fastapi import APIRouter

router = APIRouter(tags=["leads"])
