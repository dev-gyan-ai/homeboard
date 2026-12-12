"""Dashboard routes (S1-014). No router prefix: routes declare full paths (`/dashboard/...`)."""

from fastapi import APIRouter

router = APIRouter(tags=["dashboard"])
