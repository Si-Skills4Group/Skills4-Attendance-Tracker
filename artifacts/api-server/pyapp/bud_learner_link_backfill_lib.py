"""Backfills bud_learner_link rows for already-matched learners that never
got one -- see bootstrap.py's bud_learner_link_backfill_status comment for
the full why. In short: _classify_existing_learner_update
(bud_sync_lib.py) only ever runs status-change detection when `accepted`
(this learner's last-accepted Bud snapshot) is non-empty, and a link -- the
only thing that ever populates `accepted` -- is normally created at commit
time via _upsert_learner_link. Since existing_update items have never had a
review/commit path anywhere in the frontend, a learner's first-ever
observation can sit unresolved indefinitely, permanently blocking status
detection for them. This module seeds the missing link directly from the
Bud row already resolved for that learner -- it NEVER writes to the
learners table itself, so no pending field edits (name/email/mobile/ULN/
programme) are silently applied; only the acceptance baseline is created.

Read-only (find_backfill_candidates) is kept separate from the write
(backfill_learner_links), same GET/POST split as bud_missing_source_lib.py.

Re-enrolment safety: classify_row's own ambiguity checks (a learner_reference
matching more than one current Bud row, or a learner already linked to a
different Bud record) always resolve to match_status 'conflict' with
internal_learner_id left unset -- never 'existing_update'/'unchanged' -- so
a learner who withdrew and later re-enrolled on a new standard/plan is
excluded from backfill automatically, the same way they are excluded from
every other classify_row-driven flow. This module adds no matching logic of
its own; it only reads classify_row's output."""
from __future__ import annotations

from fastapi import Request

from .allocation_reconciliation_lib import _CLEAN_MATCH_STATUSES
from .audit import write_audit_log
from .bud_sync_lib import (
    _fetch_bud_rows,
    _get_ambiguous_learner_references,
    _upsert_learner_link,
    build_bulk_lookups,
    classify_row,
)

_SAMPLE_SIZE = 20


def find_backfill_candidates(cur) -> list[dict]:
    """Read-only. Every current Bud row that classify_row resolves to a
    single, unambiguous internal learner with no bud_learner_link row yet.
    Performance: one bulk pre-load (build_bulk_lookups) instead of a
    per-row query, same as allocation_reconciliation_lib's own full-table
    classification pass -- see that module's docstring for the measured
    cost on real production row counts."""
    bud_rows = _fetch_bud_rows(cur)
    ambiguous_learner_references = _get_ambiguous_learner_references(cur)
    lookups = build_bulk_lookups(cur)
    already_linked_learner_ids = set(lookups["linksByLearnerId"].keys())

    candidates: list[dict] = []
    for bud_row in bud_rows:
        item = classify_row(cur, bud_row, None, ambiguous_learner_references, lookups)
        learner_id = item["internal_learner_id"]
        if (
            item["match_status"] not in _CLEAN_MATCH_STATUSES
            or learner_id is None
            or learner_id in already_linked_learner_ids
        ):
            continue
        learner = lookups["learnersById"].get(learner_id)
        candidates.append({
            "internalLearnerId": learner_id,
            "learnerRef": learner["learnerRef"] if learner else None,
            "firstName": learner["firstName"] if learner else None,
            "lastName": learner["lastName"] if learner else None,
            "budLearningPlanId": bud_row["learningPlanId"],
            "currentStatusDesc": bud_row.get("statusDesc"),
            "_budRow": bud_row,
        })
    return candidates


def get_backfill_status(cur) -> dict:
    """Read-only. Never triggers a backfill -- just reports what
    backfill_learner_links last left behind."""
    cur.execute(
        """
        SELECT last_attempted_at AS "lastAttemptedAt", last_triggered_by AS "lastTriggeredBy",
               last_succeeded_at AS "lastSucceededAt", last_created_count AS "lastCreatedCount",
               last_error AS "lastError"
        FROM bud_learner_link_backfill_status WHERE id = 1
        """
    )
    return cur.fetchone()


def get_backfill_preview(cur) -> dict:
    """Read-only. Combines the live eligible count/sample with the stored
    status of the last run, for the admin tool's GET route."""
    candidates = find_backfill_candidates(cur)
    sample = [{k: v for k, v in c.items() if k != "_budRow"} for c in candidates[:_SAMPLE_SIZE]]
    return {"eligibleCount": len(candidates), "sample": sample, "status": get_backfill_status(cur)}


def backfill_learner_links(cur, request: Request, session: dict) -> dict:
    """The only writer here, and the only caller of find_backfill_candidates
    that matters for mutation -- the admin-only POST /bud-learner-link-
    backfill/run route. last_attempted_at is written FIRST, as its own
    statement, so there is always a record an attempt was made even if the
    pass itself fails partway through; last_succeeded_at/last_created_count
    are only ever written on success, so a failed attempt can never
    overwrite the last known-good count (same pattern as
    refresh_missing_source_exceptions)."""
    cur.execute(
        "UPDATE bud_learner_link_backfill_status SET last_attempted_at = now(), last_triggered_by = %s WHERE id = 1",
        (session["userId"],),
    )
    try:
        candidates = find_backfill_candidates(cur)
        with cur.connection.transaction():
            for candidate in candidates:
                _upsert_learner_link(cur, candidate["internalLearnerId"], candidate["_budRow"], None)
        created_count = len(candidates)
    except Exception as exc:
        cur.execute(
            "UPDATE bud_learner_link_backfill_status SET last_error = %s WHERE id = 1",
            (str(exc),),
        )
        write_audit_log(
            request, action="bud_learner_link_backfill_failed", entity_type="bud_learner_link_backfill_status",
            new_value={"error": str(exc)},
        )
        raise

    cur.execute(
        """
        UPDATE bud_learner_link_backfill_status
        SET last_succeeded_at = now(), last_created_count = %s, last_error = NULL
        WHERE id = 1
        """,
        (created_count,),
    )
    write_audit_log(
        request, action="bud_learner_link_backfill_succeeded", entity_type="bud_learner_link_backfill_status",
        new_value={
            "createdCount": created_count,
            "sampleInternalLearnerIds": [c["internalLearnerId"] for c in candidates[:_SAMPLE_SIZE]],
        },
        cur=cur,
    )
    return {"createdCount": created_count}
