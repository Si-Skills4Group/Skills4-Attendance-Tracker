"""Standalone Fabric -> Postgres sync for bud_functional_skill_progress.

Pure Python, no PowerShell -- runs identically via GitHub Actions' OIDC-
authenticated session (after azure/login@v3) or a developer's own `az login`
session locally, since both are picked up by azure-identity's
DefaultAzureCredential. Never a managed identity, and never imports
anything from pyapp -- same isolation discipline as pyapp/fabric_import.py;
this script is not part of the FastAPI app and must never be imported by it.

Source: s4g_silver.dbo.learning_functional_skill, confirmed via direct
Fabric query (see fs_bud_sync_lib.py's module docstring) to already carry
the derived columns this app needs precomputed server-side -- this script
only splits functional_skill ("Maths - Level 1" etc.) into subject/level;
it does not re-derive status_category/progress_ratio from scratch, and it
uses the source's own _ingested_at as synced_at, never a locally-invented
timestamp.

learning_functional_skill.learningplanid is NOT the same identifier as
bud_learner_link.bud_learning_plan_id -- confirmed by direct query that the
two come from separate Fabric data models with unrelated plan-id spaces
(zero overlap across thousands of rows on either side, despite both being
real, current, same-training-provider plans). The only reliable shared key
is the BUD learner reference number, so this script joins
learning_functional_skill -> learning_plan_version (via learningplanid,
scd_currentrow=1) -> learning_apprentice_version (via apprenticeid,
scd_currentrow=1) to resolve learner_reference_number, and that is what
gets stored as bud_functional_skill_progress.learner_reference.
learning_apprentice_version can carry more than one scd_currentrow=1 row
per apprenticeid (an upstream data-quality quirk, confirmed harmless: every
case checked shares one learner_reference_number across its duplicates),
so the join picks one row per apprenticeid (most recently modified) rather
than letting the fan-out duplicate FS rows.

A learner_reference can also legitimately appear under more than one
learningplanid (a learner can have multiple apprenticeship plans, e.g. a
withdrawn one followed by a new one) -- confirmed via direct query this
affects 678 (learner_reference, functional_skill) pairs. Rather than
picking an arbitrary one and silently losing data, or raising on every such
case, the query keeps the row from that learner's most recently STARTED
plan (lpv.start_date DESC, tie-broken by lastmodifieddatetime) -- i.e. the
plan a learner is actually on right now wins over a stale/withdrawn one.
This is a specific, confirmed-safe tie-break, not a guess: a sample check
showed a withdrawn older plan and an in-progress newer plan reporting the
same Exempt status for the same skill, where start_date correctly
discriminated between them even though lastmodifieddatetime did not.

bud_functional_skill_progress is explicitly a disposable, fully-overwritable
mirror (see fs_bud_sync_lib.py's module docstring) -- a refresh replaces the
whole table's contents in one transaction, never upserts row-by-row.
"""
from __future__ import annotations

import argparse
import os
import struct
import sys

SERVER = "o7sfync5sacejjso37mcul4th4-h66crwwejjwepj4pmler6mi6ti.datawarehouse.fabric.microsoft.com"
DATABASE = "s4g_silver"

_SOURCE_COLUMNS = (
    "learner_reference", "functional_skill", "functional_skill_status",
    "_status_category", "_progress_ratio", "_ingested_at",
)
_SUBJECT_NAMES = {"maths": "math", "english": "english"}

# Resolves learner_reference via learning_plan_version/learning_apprentice_version
# rather than selecting learningplanid straight off learning_functional_skill --
# see the module docstring for why. scd_currentrow=1 picks the live version of
# each dimension; the first ROW_NUMBER() collapses learning_apprentice_version's
# occasional duplicate "current" rows per apprenticeid down to one (most recently
# modified); the second collapses a learner appearing under more than one
# learningplanid down to their most recently started plan.
_SOURCE_QUERY = """
    WITH current_apprentice AS (
        SELECT apprenticeid, learner_reference_number,
               ROW_NUMBER() OVER (PARTITION BY apprenticeid ORDER BY dw_lastmodifieddatetime DESC) AS rn
        FROM dbo.learning_apprentice_version
        WHERE scd_currentrow = 1
    ), joined AS (
        SELECT ca.learner_reference_number AS learner_reference,
               fs.functional_skill, fs.functional_skill_status,
               fs._status_category, fs._progress_ratio, fs._ingested_at,
               ROW_NUMBER() OVER (
                   PARTITION BY ca.learner_reference_number, fs.functional_skill
                   ORDER BY lpv.start_date DESC, lpv.lastmodifieddatetime DESC
               ) AS rn2
        FROM dbo.learning_functional_skill fs
        JOIN dbo.learning_plan_version lpv ON lpv.learningplanid = fs.learningplanid AND lpv.scd_currentrow = 1
        JOIN current_apprentice ca ON ca.apprenticeid = lpv.apprenticeid AND ca.rn = 1
        WHERE ca.learner_reference_number IS NOT NULL AND ca.learner_reference_number <> ''
    )
    SELECT learner_reference, functional_skill, functional_skill_status,
           _status_category, _progress_ratio, _ingested_at
    FROM joined WHERE rn2 = 1
"""


class SyncError(Exception):
    """A real problem worth failing loudly on, never guessed around."""


def _derive_subject_level(functional_skill: str) -> tuple[str, int]:
    """Splits e.g. "Maths - Level 1" into ("math", 1). The source only ever
    has 4 distinct values (English/Maths x Level 1/2) -- a value outside
    that shape is a real problem, not something to guess at or drop."""
    try:
        subject_part, level_part = functional_skill.split(" - Level ")
    except (ValueError, AttributeError):
        raise SyncError(f"Unrecognised functional_skill value: {functional_skill!r}") from None

    subject = _SUBJECT_NAMES.get(subject_part.strip().lower())
    if subject is None:
        raise SyncError(f"Unrecognised subject in functional_skill value: {functional_skill!r}")

    try:
        level = int(level_part.strip())
    except ValueError:
        raise SyncError(f"Unrecognised level in functional_skill value: {functional_skill!r}") from None

    return subject, level


# Confirmed via direct Fabric query (2026-12-10) that _status_category now
# emits 'unmapped' for two functional_skill_status values the source's own
# categorisation doesn't recognise -- bud_functional_skill_progress's check
# constraint only allows 'exempt'/'percentage'/'complete'/'unknown', so an
# unmapped row would otherwise fail the whole table's single-transaction
# write, not just itself. 'Achieved' (515 of 15,696 rows that day) clearly
# means the learner passed -- treated as 'complete', same as any other
# inactive status. 'NoAchieve' (1 row) is ambiguous, so it's treated
# conservatively as 'unknown' (still counts as requiring tuition) rather
# than guessed as inactive.
_UNMAPPED_STATUS_OVERRIDES = {"Achieved": "complete"}


def _resolve_status_category(functional_skill_status: str, status_category: str) -> str:
    if status_category != "unmapped":
        return status_category
    return _UNMAPPED_STATUS_OVERRIDES.get(functional_skill_status, "unknown")


def derive_mirror_rows(fabric_rows: list[dict]) -> list[dict]:
    """Pure transform: Fabric raw rows -> bud_functional_skill_progress
    rows. status_category/progress_ratio are passed through verbatim from
    the source's own precomputed columns -- except 'unmapped', which
    _resolve_status_category remaps to a category our schema actually
    accepts (see its docstring)."""
    mirror_rows = []
    for row in fabric_rows:
        subject, level = _derive_subject_level(row["functional_skill"])
        mirror_rows.append({
            "learner_reference": row["learner_reference"],
            "functional_skill": row["functional_skill"],
            "subject": subject,
            "level": level,
            "functional_skill_status": row["functional_skill_status"],
            "status_category": _resolve_status_category(row["functional_skill_status"], row["_status_category"]),
            "progress_ratio": row["_progress_ratio"],
            "synced_at": row["_ingested_at"],
        })
    return mirror_rows


def fetch_fabric_rows() -> list[dict]:
    """Reads the source via an Azure AD token obtained from whatever
    identity DefaultAzureCredential resolves (az login locally, OIDC
    federated credential in GitHub Actions) -- never a managed identity, so
    this does not inherit the production container's SQL-auth blocker (see
    docs/fabric-feed-migration.md)."""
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
    connection = pyodbc.connect(connection_string, attrs_before={1256: token_struct}, autocommit=True, timeout=30)
    try:
        cursor = connection.cursor()
        cursor.execute(_SOURCE_QUERY)
        rows = [dict(zip(_SOURCE_COLUMNS, row)) for row in cursor.fetchall()]
        cursor.close()
    finally:
        connection.close()
    return rows


def _connect_with_retry(
    database_url: str, *, attempts: int = 6, connect_timeout_seconds: int = 10, delay_seconds: float = 10.0,
):
    """Azure Postgres has repeatedly timed out a fresh connection attempt
    here in production (psycopg.errors.ConnectionTimeout, seen on the
    sibling sync_inclusion_from_fabric.py script, which hits the same
    database right after the same kind of several-minute Fabric read) --
    but confirmed via the server's own active_connections/
    connections_failed metrics (checked directly in Azure Monitor for one
    such incident) that the server never even sees these attempts: it
    stays healthy throughout with zero recorded failed connections. So
    this is a network-path hiccup between the GitHub Actions runner and
    Azure, not a database-side problem -- and with no connect_timeout set,
    each hung attempt was taking roughly two minutes to give up (confirmed:
    3 retries at 5s apart still took ~7 minutes total, meaning ~2 minutes
    was spent hanging per attempt, not retrying). An explicit short
    connect_timeout makes each attempt fail fast, which is what actually
    buys room for enough retries to ride out a multi-minute network blip
    without ballooning the job's total runtime. Retries only the CONNECT
    itself, and only psycopg.OperationalError (the base class
    ConnectionTimeout and similar transient failures share) -- a genuine
    data error during the write (e.g. CheckViolation) is a different
    exception branch entirely and must still fail immediately, never
    retried into the same bad row several times."""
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


def write_mirror_rows(database_url: str, mirror_rows: list[dict]) -> None:
    """One transaction: DELETE + bulk INSERT -- bud_functional_skill_progress
    is explicitly disposable/fully-overwritable, never authoritative data."""
    with _connect_with_retry(database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM bud_functional_skill_progress")
            if mirror_rows:
                cursor.executemany(
                    """
                    INSERT INTO bud_functional_skill_progress
                        (learner_reference, functional_skill, subject, level,
                         functional_skill_status, status_category, progress_ratio, synced_at)
                    VALUES (%(learner_reference)s, %(functional_skill)s, %(subject)s, %(level)s,
                            %(functional_skill_status)s, %(status_category)s, %(progress_ratio)s, %(synced_at)s)
                    """,
                    mirror_rows,
                )
        connection.commit()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Read Fabric and derive rows only -- print counts, never write to Postgres.",
    )
    args = parser.parse_args(argv)

    try:
        fabric_rows = fetch_fabric_rows()
        mirror_rows = derive_mirror_rows(fabric_rows)
    except SyncError as exc:
        print(f"Fabric read/derivation failed: {exc}", file=sys.stderr)
        return 1

    distinct_learners = len({row["learner_reference"] for row in mirror_rows})
    print(f"Fetched {len(fabric_rows)} Fabric row(s) across {distinct_learners} distinct learner(s).")

    if args.dry_run:
        print("--dry-run: not writing to Postgres.")
        return 0

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        print("DATABASE_URL must be set to write the refreshed mirror table.", file=sys.stderr)
        return 1

    write_mirror_rows(database_url, mirror_rows)
    print(f"Wrote {len(mirror_rows)} row(s) to bud_functional_skill_progress.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
