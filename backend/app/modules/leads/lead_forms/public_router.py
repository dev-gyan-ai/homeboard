"""Public lead-form routes (S1-006 fills this file).

Mounted by `app.main` under `/api/v1/public` WITHOUT the CSRF dependency, so a route declared as
`/lead-forms/{public_key}` is served at `/api/v1/public/lead-forms/{public_key}`. Public routes
take no cookies and no TenantContext, and each one is listed in the tenancy registry's
`GLOBAL_ROUTES` with a reason."""

from fastapi import APIRouter

router = APIRouter(tags=["public"])
