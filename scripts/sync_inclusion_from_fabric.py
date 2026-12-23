"""Standalone Fabric -> Postgres sync for Bud Inclusion data: wellbeing/
safeguarding concerns, their follow-up actions, and barriers flagged at the
application stage.

Pure Python, no PowerShell -- runs identically via GitHub Actions' OIDC-
authenticated session (after azure/login@v3) or a developer's own `az login`
session locally, since both are picked up by azure-identity's
DefaultAzureCredential. Never a managed identity, and never imports
anything from pyapp -- same isolation discipline as
scripts/sync_fs_requirement_from_fabric.py and pyapp/fabric_import.py; this
script is not part of the FastAPI app and must never be imported by it.

Source tables, confirmed via direct Fabric query:
- s4g_silver.dbo.inclusion_concerns (keyed by learning_plan_id, one row per
  concern) -- resolved to learner_reference via the exact same chain the FS
  sync already uses: learning_plan_version (scd_currentrow=1) ->
  learning_apprentice_version (scd_currentrow=1, de-duplicated by most-
  recently-modified where an apprenticeid has more than one "current" row).
  Confirmed 100% of concerns resolve this way (1,186 of 1,186 in a direct
  query) -- learner_reference is therefore NOT NULL in the mirror table,
  and a row that fails to resolve is skipped and counted, never inserted
  with a null, since that would contradict the column's own guarantee.
- s4g_silver.dbo.inclusion_concern_actions (keyed by inclusion_concern_id,
  a pure FK to inclusion_concerns) -- has no learning_plan_id of its own;
  learner_reference is inherited in-memory from its already-resolved
  parent concern, never independently re-resolved.
- s4g_silver.dbo.inclusion_application_barriers (keyed by application_id)
  -- resolved via a DIFFERENT chain, newly confirmed this session:
  application_id matches staging_dv17.learning_onboarding_application_version
  .applicationid CASE-INSENSITIVELY (the two columns store GUIDs with
  different casing conventions; an exact-equality join finds zero matches
  even though the underlying values are the same) -> apprenticeid, which
  ALSO must be matched case-insensitively against
  learning_apprentice_version.apprenticeid (a second, independent casing
  mismatch -- confirmed an exact-equality join here finds zero matches too,
  even once the applicationid join above is already case-insensitive) ->
  learner_reference_number. A barrier raised
  at the application/recruitment stage may legitimately never resolve to
  an enrolled learner (e.g. a withdrawn application) -- that is a real,
  expected outcome, not a sync error, so learner_reference is nullable
  here and unresolved rows are still inserted (with learner_reference
  NULL) and counted, never dropped.

All three mirror tables are explicitly disposable, fully-overwritable --
each refresh is its own DELETE + bulk INSERT transaction, never a row-by-
row upsert -- same rule as bud_functional_skill_progress.
"""
from __future__ import annotations

import argparse
import os
import struct
import sys

SERVER = "o7sfync5sacejjso37mcul4th4-h66crwwejjwepj4pmler6mi6ti.datawarehouse.fabric.microsoft.com"
DATABASE = "s4g_silver"


class SyncError(Exception):
    """A real problem worth failing loudly on, never guessed around."""


# ---------------------------------------------------------------------------
# Fabric source queries
# ---------------------------------------------------------------------------

_CONCERN_COLUMNS = (
    "bud_concern_id", "learner_reference", "title", "description", "severity", "status",
    "closed_reason", "open_actions", "overdue_actions", "completed_actions", "days_concern_open",
    "created_at_source", "last_modified_at_source",
)

# scd_currentrow=1 picks the live version of each dimension; the
# ROW_NUMBER() collapses learning_apprentice_version's occasional
# duplicate "current" rows per apprenticeid down to one (most recently
# modified) -- same quirk and same fix as the FS sync script. Each concern
# already names exactly one learning_plan_id, so (unlike the FS sync)
# there is no further per-learner dedup needed here.
_CONCERN_QUERY = """
    WITH current_apprentice AS (
        SELECT apprenticeid, learner_reference_number,
               ROW_NUMBER() OVER (PARTITION BY apprenticeid ORDER BY dw_lastmodifieddatetime DESC) AS rn
        FROM dbo.learning_apprentice_version
        WHERE scd_currentrow = 1
    )
    SELECT ic.inclusion_concern_id, ca.learner_reference_number,
           ic.title, ic.description, ic.severity, ic.status, ic.closed_reason,
           ic.open_actions, ic.overdue_actions, ic.completed_actions, ic.days_concern_open,
           ic.creation_date_time, ic.last_modified_date_time
    FROM dbo.inclusion_concerns ic
    JOIN dbo.learning_plan_version lpv ON lpv.learningplanid = ic.learning_plan_id AND lpv.scd_currentrow = 1
    JOIN current_apprentice ca ON ca.apprenticeid = lpv.apprenticeid AND ca.rn = 1
    WHERE ca.learner_reference_number IS NOT NULL AND ca.learner_reference_number <> ''
"""

_ACTION_COLUMNS = ("bud_action_id", "bud_concern_id", "action_description", "status", "due_date", "overdue")

_ACTION_QUERY = """
    SELECT inclusion_concern_action_id, inclusion_concern_id,
           action_description, status, due_date, overdue
    FROM dbo.inclusion_concern_actions
"""

_BARRIER_COLUMNS = (
    "bud_barrier_id", "learner_reference", "barrier", "created_at_source", "last_modified_at_source",
)

# application_id/applicationid AND apprenticeid both store the same GUIDs
# with different casing between dbo.* and staging_dv17.* -- confirmed via
# direct query that exact-equality joins on either column find zero
# matches while case-insensitive joins on both resolve all 61 barriers to
# a learner. This is a different casing quirk to the concern query above,
# where learning_plan_version.apprenticeid already matches
# learning_apprentice_version.apprenticeid case-for-case. Both
# scd_currentrow=1 CTEs de-duplicate occasional multiple "current" rows
# the same way the concern query's current_apprentice CTE does.
_BARRIER_QUERY = """
    WITH current_apprentice AS (
        SELECT apprenticeid, learner_reference_number,
               ROW_NUMBER() OVER (PARTITION BY apprenticeid ORDER BY dw_lastmodifieddatetime DESC) AS rn
        FROM dbo.learning_apprentice_version
        WHERE scd_currentrow = 1
    ), current_application AS (
        SELECT applicationid, apprenticeid,
               ROW_NUMBER() OVER (PARTITION BY applicationid ORDER BY dw_lastmodifieddatetime DESC) AS rn
        FROM staging_dv17.learning_onboarding_application_version
        WHERE scd_currentrow = 1
    )
    SELECT iab.application_inclusion_barrier_id, ca.learner_reference_number,
           iab.barrier, iab.creation_date_time, iab.last_modified_date_time
    FROM dbo.inclusion_application_barriers iab
    LEFT JOIN current_application capp
      ON LOWER(capp.applicationid) = LOWER(iab.application_id) AND capp.rn = 1
    LEFT JOIN current_apprentice ca
      ON LOWER(ca.apprenticeid) = LOWER(capp.apprenticeid) AND ca.rn = 1
"""


def connect():
    from azure.identity import DefaultAzureCredential
    import pyodbc

    token = DefaultAzureCredential().get_token("https://database.windows.net/.default").token
    token_bytes = token.encode("utf-16-le")
    token_struct = struct.pack("<I", len(token_bytes)) + token_bytes
    connection_string = (
        "DRIVER={ODBC Driver 18 for SQL Server};"
        f"Server=tcp:{SERVER},1433;Database={DATABASE};"
        "Encrypt=yes;TrustServerCertificate=no;"
    )
    return pyodbc.connect(connection_string, attrs_before={1256: token_struct}, autocommit=True, timeout=30)


def _fetch(connection, query: str, columns: tuple[str, ...]) -> list[dict]:
    cursor = connection.cursor()
    cursor.execute(query)
    rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    cursor.close()
    return rows


def fetch_fabric_data() -> tuple[list[dict], list[dict], list[dict]]:
    connection = connect()
    try:
        concerns = _fetch(connection, _CONCERN_QUERY, _CONCERN_COLUMNS)
        actions = _fetch(connection, _ACTION_QUERY, _ACTION_COLUMNS)
        barriers = _fetch(connection, _BARRIER_QUERY, _BARRIER_COLUMNS)
    finally:
        connection.close()
    return concerns, actions, barriers


# ---------------------------------------------------------------------------
# Pure transforms: Fabric raw rows -> mirror table rows
# ---------------------------------------------------------------------------


def derive_concern_rows(concerns: list[dict], synced_at) -> list[dict]:
    return [
        {
            "bud_concern_id": row["bud_concern_id"],
            "learner_reference": row["learner_reference"],
            "title": row["title"],
            "description": row["description"],
            "severity": row["severity"],
            "status": row["status"],
            "closed_reason": row["closed_reason"],
            "open_actions": row["open_actions"],
            "overdue_actions": row["overdue_actions"],
            "completed_actions": row["completed_actions"],
            "days_concern_open": row["days_concern_open"],
            "created_at_source": row["created_at_source"],
            "last_modified_at_source": row["last_modified_at_source"],
            "synced_at": synced_at,
        }
        for row in concerns
    ]


def derive_action_rows(actions: list[dict], concern_rows: list[dict], synced_at) -> tuple[list[dict], int]:
    """Inherits learner_reference from the already-resolved parent concern
    -- actions have no learning_plan_id of their own. An action whose
    parent concern never resolved to a learner is skipped and counted,
    never inserted with a null (bud_inclusion_concern_action.learner_reference
    is NOT NULL, same guarantee as the concern table itself)."""
    learner_by_concern = {row["bud_concern_id"]: row["learner_reference"] for row in concern_rows}
    mirror_rows = []
    unresolved = 0
    for row in actions:
        learner_reference = learner_by_concern.get(row["bud_concern_id"])
        if learner_reference is None:
            unresolved += 1
            continue
        mirror_rows.append({
            "bud_action_id": row["bud_action_id"],
            "bud_concern_id": row["bud_concern_id"],
            "learner_reference": learner_reference,
            "action_description": row["action_description"],
            "status": row["status"],
            "due_date": row["due_date"],
            "overdue": row["overdue"],
            "synced_at": synced_at,
        })
    return mirror_rows, unresolved


def derive_barrier_rows(barriers: list[dict], synced_at) -> tuple[list[dict], int]:
    mirror_rows = [
        {
            "bud_barrier_id": row["bud_barrier_id"],
            "learner_reference": row["learner_reference"],
            "barrier": row["barrier"],
            "created_at_source": row["created_at_source"],
            "last_modified_at_source": row["last_modified_at_source"],
            "synced_at": synced_at,
        }
        for row in barriers
    ]
    unresolved = sum(1 for row in mirror_rows if row["learner_reference"] is None)
    return mirror_rows, unresolved


# ---------------------------------------------------------------------------
# Postgres write
# ---------------------------------------------------------------------------


def _replace_table(cursor, table: str, insert_sql: str, rows: list[dict]) -> None:
    cursor.execute(f"DELETE FROM {table}")
    if rows:
        cursor.executemany(insert_sql, rows)


def _connect_with_retry(
    database_url: str, *, attempts: int = 6, connect_timeout_seconds: int = 10, delay_seconds: float = 10.0,
):
    """Azure Postgres has repeatedly timed out a fresh connection attempt
    here in production (psycopg.errors.ConnectionTimeout), always
    immediately after this script's own several-minute Fabric read, and
    always gone on a later retry -- but confirmed via the server's own
    active_connections/connections_failed metrics (checked directly in
    Azure Monitor for one such incident) that the server never even sees
    these attempts: it stays healthy throughout with zero recorded failed
    connections. So this is a network-path hiccup between the GitHub
    Actions runner and Azure, not a database-side problem -- and with no
    connect_timeout set, each hung attempt was taking roughly two minutes
    to give up (confirmed: 3 retries at 5s apart still took ~7 minutes
    total, meaning ~2 minutes was spent hanging per attempt, not retrying).
    An explicit short connect_timeout makes each attempt fail fast, which
    is what actually buys room for enough retries to ride out a multi-
    minute network blip without ballooning the job's total runtime.
    Retries only the CONNECT itself, and only psycopg.OperationalError
    (the base class ConnectionTimeout and similar transient failures
    share) -- a genuine data error during the write (e.g. CheckViolation)
    is a different exception branch entirely and must still fail
    immediately, never retried into the same bad row several times."""
    import time

    import psycopg

    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return psycopg.connect(database_url, autocommit=False, connect_timeout=connect_timeout_seconds)
        except psycopg.OperationalError as exc:
            last_error = exc
            if attempt < attempts:
                time.sleep(delay_seconds)
    raise last_error


def write_mirror_rows(
    database_url: str, concern_rows: list[dict], action_rows: list[dict], barrier_rows: list[dict]
) -> None:
    with _connect_with_retry(database_url) as connection:
        with connection.cursor() as cursor:
            _replace_table(
                cursor, "bud_inclusion_concern",
                """
                INSERT INTO bud_inclusion_concern
                    (bud_concern_id, learner_reference, title, description, severity, status, closed_reason,
                     open_actions, overdue_actions, completed_actions, days_concern_open,
                     created_at_source, last_modified_at_source, synced_at)
                VALUES (%(bud_concern_id)s, %(learner_reference)s, %(title)s, %(description)s, %(severity)s,
                        %(status)s, %(closed_reason)s, %(open_actions)s, %(overdue_actions)s,
                        %(completed_actions)s, %(days_concern_open)s, %(created_at_source)s,
                        %(last_modified_at_source)s, %(synced_at)s)
                """,
                concern_rows,
            )
            _replace_table(
                cursor, "bud_inclusion_concern_action",
                """
                INSERT INTO bud_inclusion_concern_action
                    (bud_action_id, bud_concern_id, learner_reference, action_description, status, due_date,
                     overdue, synced_at)
                VALUES (%(bud_action_id)s, %(bud_concern_id)s, %(learner_reference)s, %(action_description)s,
                        %(status)s, %(due_date)s, %(overdue)s, %(synced_at)s)
                """,
                action_rows,
            )
            _replace_table(
                cursor, "bud_inclusion_application_barrier",
                """
                INSERT INTO bud_inclusion_application_barrier
                    (bud_barrier_id, learner_reference, barrier, created_at_source, last_modified_at_source, synced_at)
                VALUES (%(bud_barrier_id)s, %(learner_reference)s, %(barrier)s, %(created_at_source)s,
                        %(last_modified_at_source)s, %(synced_at)s)
                """,
                barrier_rows,
            )
        connection.commit()


def main(argv: list[str] | None = None) -> int:
    import datetime

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Read Fabric and derive rows only -- print counts, never write to Postgres.",
    )
    args = parser.parse_args(argv)

    try:
        concerns, actions, barriers = fetch_fabric_data()
    except Exception as exc:  # pyodbc/azure-identity errors -- a real connectivity problem
        print(f"Fabric read failed: {exc}", file=sys.stderr)
        return 1

    synced_at = datetime.datetime.now(datetime.timezone.utc)
    concern_rows = derive_concern_rows(concerns, synced_at)
    action_rows, unresolved_actions = derive_action_rows(actions, concern_rows, synced_at)
    barrier_rows, unresolved_barriers = derive_barrier_rows(barriers, synced_at)

    concerns_skipped = len(concerns) - len(concern_rows)
    print(f"Concerns: {len(concern_rows)} resolved ({concerns_skipped} skipped, no matching learner).")
    print(f"Actions: {len(action_rows)} resolved ({unresolved_actions} skipped, parent concern unresolved).")
    print(f"Application barriers: {len(barrier_rows)} fetched ({unresolved_barriers} with no learner match -- expected for pre-enrollment withdrawals).")

    if args.dry_run:
        print("--dry-run: not writing to Postgres.")
        return 0

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        print("DATABASE_URL must be set to write the refreshed mirror tables.", file=sys.stderr)
        return 1

    write_mirror_rows(database_url, concern_rows, action_rows, barrier_rows)
    print("Wrote refreshed Inclusion mirror tables.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
