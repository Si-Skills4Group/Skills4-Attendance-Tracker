"""Read-only access to Bud Inclusion data (wellbeing/safeguarding concerns,
their follow-up actions, and barriers flagged at the application stage).

Sourced from Fabric s4g_silver -- see scripts/sync_inclusion_from_fabric.py
for the sync that populates bud_inclusion_concern / bud_inclusion_concern_action
/ bud_inclusion_application_barrier. Unlike fs_bud_sync_lib, there is no
preview/approve/commit workflow here -- this is reporting data the app
reads, never requirement data the app writes from. Every route this module
backs is gated by auth.require_inclusion_access (see its docstring), not by
role -- contains free-text special-category data."""
from __future__ import annotations

from fastapi import HTTPException

_CONCERN_SELECT = """
    SELECT c.id, c.bud_concern_id AS "budConcernId", c.learner_reference AS "learnerReference",
           c.title, c.description, c.severity, c.status, c.closed_reason AS "closedReason",
           c.open_actions AS "openActions", c.overdue_actions AS "overdueActions",
           c.completed_actions AS "completedActions", c.days_concern_open AS "daysConcernOpen",
           c.created_at_source AS "createdAtSource", c.last_modified_at_source AS "lastModifiedAtSource",
           c.synced_at AS "syncedAt",
           CASE WHEN l.id IS NOT NULL THEN concat(l.first_name, ' ', l.last_name) END AS "learnerName",
           l.learner_ref AS "learnerRef", l.status AS "learnerStatus", co.name AS "cohortName"
    FROM bud_inclusion_concern c
    LEFT JOIN learners l ON l.learner_ref = c.learner_reference
    LEFT JOIN cohorts co ON co.id = l.cohort_id
"""

_ACTION_SELECT = """
    SELECT a.id, a.bud_action_id AS "budActionId", a.bud_concern_id AS "budConcernId",
           a.learner_reference AS "learnerReference", a.action_description AS "actionDescription",
           a.status, a.due_date AS "dueDate", a.overdue, a.synced_at AS "syncedAt"
    FROM bud_inclusion_concern_action a
"""

_BARRIER_SELECT = """
    SELECT b.id, b.bud_barrier_id AS "budBarrierId", b.learner_reference AS "learnerReference",
           b.barrier, b.created_at_source AS "createdAtSource",
           b.last_modified_at_source AS "lastModifiedAtSource", b.synced_at AS "syncedAt",
           CASE WHEN l.id IS NOT NULL THEN concat(l.first_name, ' ', l.last_name) END AS "learnerName",
           l.learner_ref AS "learnerRef"
    FROM bud_inclusion_application_barrier b
    LEFT JOIN learners l ON l.learner_ref = b.learner_reference
"""


def inclusion_concern_severity_sql(learner_ref_column: str) -> str:
    """SQL fragment (scalar subquery): the severity ('High'/'Medium'/'Low')
    of this learner's most severe currently-OPEN Inclusion concern, or NULL
    when they have none -- the source for a flag next to a learner's name
    on the learners list (mirrors secondary_enrollment_lib's
    functional_skills_subjects_sql, which plays the same "badge next to the
    name" role for Functional Skills). Deliberately just the single worst
    severity, never every open concern or any free-text detail. Unlike the
    rest of this module, this is NOT gated by canViewInclusionData -- by
    design, every user may see that a learner has an open concern and its
    severity (so they're aware to be mindful), just not what the concern
    actually is; the full picture (title, description, actions) stays
    behind the gated Inclusion Concerns report. `learner_ref_column` must be
    a trusted SQL column reference composed by the caller, never raw user
    input."""
    return f"""(
        SELECT c.severity
        FROM bud_inclusion_concern c
        WHERE c.learner_reference = {learner_ref_column} AND c.status = 'Open'
        ORDER BY CASE c.severity WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 WHEN 'Low' THEN 3 ELSE 4 END, c.id
        LIMIT 1
    )"""


def list_concerns(
    cur,
    learner_reference: str | None,
    cohort_id: int | None,
    status: str | None,
    severity: str | None,
    page: int,
    page_size: int,
) -> dict:
    clauses: list[str] = []
    params: list = []
    if learner_reference:
        clauses.append("c.learner_reference = %s")
        params.append(learner_reference)
    if cohort_id is not None:
        clauses.append("l.cohort_id = %s")
        params.append(cohort_id)
    if status:
        clauses.append("c.status = %s")
        params.append(status)
    if severity:
        clauses.append("c.severity = %s")
        params.append(severity)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    cur.execute(
        f"""
        SELECT count(*)::int AS count FROM bud_inclusion_concern c
        LEFT JOIN learners l ON l.learner_ref = c.learner_reference
        {where}
        """,
        params,
    )
    total = cur.fetchone()["count"]

    cur.execute(
        f"{_CONCERN_SELECT} {where} ORDER BY c.last_modified_at_source DESC NULLS LAST LIMIT %s OFFSET %s",
        [*params, page_size, (page - 1) * page_size],
    )
    return {"items": cur.fetchall(), "total": total, "page": page, "pageSize": page_size}


def get_concern(cur, concern_id: int) -> dict:
    cur.execute(f"{_CONCERN_SELECT} WHERE c.id = %s", (concern_id,))
    concern = cur.fetchone()
    if not concern:
        raise HTTPException(status_code=404, detail="Inclusion concern not found")
    return concern


def list_concern_actions(cur, concern_id: int) -> dict:
    concern = get_concern(cur, concern_id)
    cur.execute(
        f"{_ACTION_SELECT} WHERE a.bud_concern_id = %s ORDER BY a.due_date NULLS LAST, a.id",
        (concern["budConcernId"],),
    )
    return {"items": cur.fetchall()}


def list_application_barriers(
    cur, learner_reference: str | None, barrier: str | None, page: int, page_size: int
) -> dict:
    clauses: list[str] = []
    params: list = []
    if learner_reference:
        clauses.append("b.learner_reference = %s")
        params.append(learner_reference)
    if barrier:
        clauses.append("b.barrier = %s")
        params.append(barrier)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    cur.execute(f"SELECT count(*)::int AS count FROM bud_inclusion_application_barrier b {where}", params)
    total = cur.fetchone()["count"]

    cur.execute(
        f"{_BARRIER_SELECT} {where} ORDER BY b.created_at_source DESC NULLS LAST LIMIT %s OFFSET %s",
        [*params, page_size, (page - 1) * page_size],
    )
    return {"items": cur.fetchall(), "total": total, "page": page, "pageSize": page_size}
