"""Leads routes. No router prefix: routes declare full paths (`/leads/...`).

S1-003 owns this file: it includes the sub-routers (`activity`, `lead_forms`) first, then
declares the `/leads...` routes."""

from fastapi import APIRouter

router = APIRouter(tags=["leads"])
