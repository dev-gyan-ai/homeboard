"""AC3: every registered tenant resource, every operation, at the service and the API layer.

As organization A's owner, B's record is never found, listed, changed or deleted, and the same
operation on A's own record works (the positive control). Test ids: `<resource>-<op>-<layer>`.
"""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from tests.tenancy.harness import (
    TenantWorld,
    assert_api_isolation,
    assert_service_isolation,
)
from tests.tenancy.registry import OPS, TENANT_RESOURCES, Op, TenantResource


def _cases() -> list[pytest.ParameterSet]:
    cases = []
    for resource in TENANT_RESOURCES:
        for op in OPS:
            for layer, ops in (("service", resource.service), ("api", resource.api)):
                if ops is not None and getattr(ops, op) is not None:
                    cases.append(
                        pytest.param(resource, op, layer, id=f"{resource.name}-{op}-{layer}")
                    )
    return cases


CASES = _cases()


@pytest.mark.parametrize(("resource", "op", "layer"), CASES)
async def test_tenant_isolation(
    resource: TenantResource,
    op: Op,
    layer: str,
    tenant_world: TenantWorld,
    db_session: AsyncSession,
) -> None:
    if layer == "service":
        await assert_service_isolation(resource, op, tenant_world, db_session)
    else:
        await assert_api_isolation(resource, op, tenant_world, db_session)


def test_every_resource_with_ops_has_cases() -> None:
    """Guards against a parametrization that silently produces nothing."""
    names = {p.values[0].name for p in CASES}  # type: ignore[union-attr]
    with_ops = {r.name for r in TENANT_RESOURCES if r.service or r.api}
    assert with_ops
    assert names == with_ops


async def test_world_call_is_a_against_b(tenant_world: TenantWorld) -> None:
    """AC1 helper: any endpoint, as A's user, aimed at B's organization."""
    response = await tenant_world.call(
        tenant_world.a,
        "POST /api/v1/organizations/{organization_id}/activate",
        organization_id=tenant_world.b.organization_id,
    )
    assert response.status_code == 404
    own = await tenant_world.call(
        tenant_world.a,
        "POST /api/v1/organizations/{organization_id}/activate",
        organization_id=tenant_world.a.organization_id,
    )
    assert own.status_code == 204
