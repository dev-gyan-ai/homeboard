## Ticket

Ticket ID: S?-??? ([docs/tickets/](../docs/tickets/))
PR title is a Conventional Commit (for example `feat: add x`).

## Summary

<!-- What changed and why -->

## Checklist

- [ ] Ticket ID filled in above and linked to its file in `docs/tickets/`
- [ ] Tests added or updated, with every acceptance criterion mapped to a test
- [ ] Tenant isolation considered (new tables have a tenant-isolation test)
- [ ] Mobile checked at 375 px (or N/A)
- [ ] API client regenerated if endpoints changed
- [ ] Migrations are backward-compatible
- [ ] No secrets or `.env` files committed
- [ ] Makefile target added or changed: README command row updated
