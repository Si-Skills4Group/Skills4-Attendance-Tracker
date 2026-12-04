"""Bud Inclusion data -- read-only, Inclusion-access-gated. See
pyapp/inclusion_lib.py for the query logic; this router is deliberately
thin, mirroring routers/fs_bud_sync.py's own convention."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from .. import inclusion_lib
from ..auth import require_inclusion_access
from ..db import get_cursor

router = APIRouter(tags=["inclusion"])


@router.get("/inclusion/concerns")
def list_concerns(
    learnerReference: str | None = None,
    cohortId: int | None = None,
    status: str | None = None,
    severity: str | None = None,
    page: int = 1,
    pageSize: Annotated[int, Query(ge=1, le=200)] = 25,
    _session: dict = Depends(require_inclusion_access),
):
    with get_cursor() as cur:
        return inclusion_lib.list_concerns(cur, learnerReference, cohortId, status, severity, page, pageSize)


@router.get("/inclusion/concerns/{concern_id}")
def get_concern(concern_id: int, _session: dict = Depends(require_inclusion_access)):
    with get_cursor() as cur:
        return inclusion_lib.get_concern(cur, concern_id)


@router.get("/inclusion/concerns/{concern_id}/actions")
def list_concern_actions(concern_id: int, _session: dict = Depends(require_inclusion_access)):
    with get_cursor() as cur:
        return inclusion_lib.list_concern_actions(cur, concern_id)


@router.get("/inclusion/application-barriers")
def list_application_barriers(
    learnerReference: str | None = None,
    barrier: str | None = None,
    page: int = 1,
    pageSize: Annotated[int, Query(ge=1, le=200)] = 25,
    _session: dict = Depends(require_inclusion_access),
):
    with get_cursor() as cur:
        return inclusion_lib.list_application_barriers(cur, learnerReference, barrier, page, pageSize)
