"""Admin tool: backfills bud_learner_link rows for already-matched learners
that never got one -- see bud_learner_link_backfill_lib.py's module
docstring. Same read/write split as bud_missing_source.py: GET never
triggers the backfill, only POST /run does."""
from fastapi import APIRouter, Depends, Request

from ..auth import require_admin
from ..bud_learner_link_backfill_lib import backfill_learner_links, find_status_drift, get_backfill_preview
from ..db import get_cursor

router = APIRouter(tags=["bud-learner-link-backfill"])


@router.get("/bud-learner-link-backfill/status")
def get_bud_learner_link_backfill_status(_session: dict = Depends(require_admin)):
    """Read-only: how many currently, unambiguously matched learners have no
    bud_learner_link row yet (recomputed fresh against the current Bud
    source every call -- see find_backfill_candidates), a sample of them,
    and the stored status of the last POST /run. Performs NO writes."""
    with get_cursor() as cur:
        return get_backfill_preview(cur)


@router.post("/bud-learner-link-backfill/run")
def post_bud_learner_link_backfill_run(request: Request, session: dict = Depends(require_admin)):
    """Runs the backfill now and returns the refreshed preview (same shape
    as GET) so the frontend can show the updated eligible count without a
    second round trip. Never writes to the learners table itself -- only
    ever creates/updates bud_learner_link rows."""
    with get_cursor() as cur:
        backfill_learner_links(cur, request, session)
        return get_backfill_preview(cur)


@router.get("/bud-learner-link-backfill/status-drift")
def get_bud_learner_link_status_drift(_session: dict = Depends(require_admin)):
    """One-off, read-only diagnostic: learners whose bud_learner_link
    accepted baseline implies a different learners.status than they
    currently hold -- see find_status_drift's own docstring for why this
    can only ever surface pre-existing drift uncovered by a backfill, never
    grow under normal operation."""
    with get_cursor() as cur:
        return {"items": find_status_drift(cur)}
