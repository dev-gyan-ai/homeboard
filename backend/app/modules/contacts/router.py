"""Contacts routes. No router prefix: routes declare full paths (`/contacts/...`)."""

from fastapi import APIRouter

router = APIRouter(tags=["contacts"])
