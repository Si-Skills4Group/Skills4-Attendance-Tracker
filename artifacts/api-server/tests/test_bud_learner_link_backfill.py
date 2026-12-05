"""See bud_learner_link_backfill_lib.py's module docstring for the full
why: a bud_learner_link row is normally only created when an Administrator
approves+commits a learner's first existing_update item, but that item has
no review UI anywhere in the app, so in practice most already-matched
learners never get one -- permanently blocking status-change detection for
them. Every test here checks the learner's OWN record (first_name,
last_name, email, mobile, programme, uln, status) is completely untouched
-- this module only ever writes to bud_learner_link."""
import json

from pyapp.bud_learner_link_backfill_lib import (
    backfill_learner_links,
    find_backfill_candidates,
    find_status_drift,
    get_backfill_status,
)
from pyapp.bud_sync_lib import classify_row


class TestFindBackfillCandidates:
    def test_a_matched_learner_with_no_link_is_a_candidate(self, db, learner_factory, bud_row_factory):
        learner = learner_factory(learner_ref="REF-BACKFILL-1", status="active")
        plan = bud_row_factory(learner_reference="REF-BACKFILL-1", status_desc="In Progress")

        candidates = find_backfill_candidates(db)
        candidate = next(c for c in candidates if c["internalLearnerId"] == learner["id"])
        assert candidate["budLearningPlanId"] == plan["learningPlanId"]
        assert candidate["currentStatusDesc"] == "In Progress"

    def test_a_learner_that_already_has_a_link_is_not_a_candidate(
        self, db, learner_factory, bud_row_factory, baseline_factory, admin_user, request_factory,
    ):
        from pyapp.bud_sync_lib import run_commit, run_preview, update_item

        learner = learner_factory(learner_ref="REF-BACKFILL-LINKED", status="active")
        bud_row_factory(learner_reference="REF-BACKFILL-LINKED", status_desc="In Progress")
        baseline_factory()
        job = run_preview(db, request_factory(admin_user), admin_user)
        db.execute(
            "SELECT id FROM bud_sync_item WHERE sync_job_id = %s AND internal_learner_id = %s",
            (job["id"], learner["id"]),
        )
        item_id = db.fetchone()["id"]
        update_item(db, job["id"], item_id, None, True)
        run_commit(db, job["id"], [item_id], "establish link", None, request_factory(admin_user), admin_user)

        candidates = find_backfill_candidates(db)
        assert not any(c["internalLearnerId"] == learner["id"] for c in candidates)

    def test_an_ambiguous_learner_reference_is_never_a_candidate(self, db, learner_factory, bud_row_factory):
        """A learner who withdrew and later re-enrolled on a new standard
        has two current Bud rows sharing the same learner_reference --
        classify_row resolves this to 'conflict' with no internal_learner_id,
        never 'existing_update'/'unchanged', so it must never be backfilled
        (backfilling the wrong one of two ambiguous plans would seed the
        wrong acceptance baseline for a real re-enrolment)."""
        learner = learner_factory(learner_ref="REF-BACKFILL-AMBIG", status="active")
        bud_row_factory(learner_reference="REF-BACKFILL-AMBIG", status_desc="Withdrawn")
        bud_row_factory(learner_reference="REF-BACKFILL-AMBIG", status_desc="In Progress")

        candidates = find_backfill_candidates(db)
        assert not any(c["internalLearnerId"] == learner["id"] for c in candidates)

    def test_a_learner_matched_via_two_different_references_sharing_a_uln_is_never_a_candidate(
        self, db, learner_factory, bud_row_factory,
    ):
        """Real production bug (confirmed 2026-12-05): a learner can have an
        old, completed Bud enrolment and a new, in-progress one under TWO
        DIFFERENT learner_reference values that share the same uln -- the
        old one never overlaps learner_ref (so it's invisible to the
        ambiguous-learner-reference guard above), but both independently
        resolve to the same internal learner, one via a direct learner_ref
        match and the other via the uln fallback. Guessing via write order
        previously linked several real learners to their stale, superseded
        enrolment instead of their current one. Must be excluded entirely,
        like any other conflict -- never silently picked by whichever row
        happens to be classified last."""
        learner = learner_factory(learner_ref="REF-BACKFILL-NEW", uln="ULN-SHARED-1", status="active")
        bud_row_factory(learner_reference="REF-BACKFILL-OLD", unique_learner_number="ULN-SHARED-1",
                         status_desc="Completed", programme_name="Old Completed Programme")
        bud_row_factory(learner_reference="REF-BACKFILL-NEW", unique_learner_number="ULN-SHARED-1",
                         status_desc="In Progress", programme_name="New Current Programme")

        candidates = find_backfill_candidates(db)
        assert not any(c["internalLearnerId"] == learner["id"] for c in candidates)


class TestBackfillLearnerLinks:
    def test_creates_a_link_without_touching_the_learner_record(
        self, db, learner_factory, bud_row_factory, admin_user, request_factory,
    ):
        learner = learner_factory(
            learner_ref="REF-BACKFILL-2", status="active",
            first_name="Original", last_name="Name", email=None, mobile=None, programme="Original Programme",
        )
        plan = bud_row_factory(
            learner_reference="REF-BACKFILL-2", status_desc="In Progress",
            learner_forename="Bud Forename", learner_surname="Bud Surname",
            learner_email="bud@example.com", learner_mobile="07000000000", programme_name="Bud Programme",
        )

        result = backfill_learner_links(db, request_factory(admin_user), admin_user)
        assert result["createdCount"] == 1

        db.execute("SELECT * FROM bud_learner_link WHERE internal_learner_id = %s", (learner["id"],))
        link = db.fetchone()
        assert link is not None
        assert link["bud_learning_plan_id"] == plan["learningPlanId"]
        assert link["accepted_values"]["statusDesc"] == "In Progress"
        assert link["accepted_values"]["firstName"] == "Bud Forename"

        db.execute(
            "SELECT first_name, last_name, email, mobile, programme FROM learners WHERE id = %s", (learner["id"],),
        )
        unchanged = db.fetchone()
        assert unchanged["first_name"] == "Original"
        assert unchanged["last_name"] == "Name"
        assert unchanged["email"] is None
        assert unchanged["mobile"] is None
        assert unchanged["programme"] == "Original Programme"

    def test_unblocks_status_change_detection_on_the_next_classification(
        self, db, learner_factory, bud_row_factory, admin_user, request_factory,
    ):
        """The actual bug this backfill fixes: before it runs, a status
        change for this learner is invisible (accepted is always {}); after
        it runs, the exact same kind of change is detected normally."""
        learner = learner_factory(learner_ref="REF-BACKFILL-UNBLOCK", status="active")
        plan = bud_row_factory(learner_reference="REF-BACKFILL-UNBLOCK", status_desc="In Progress")

        before = classify_row(db, plan, None)
        assert before["match_status"] == "existing_update"
        assert "statusChange" not in before["proposed_values"]

        backfill_learner_links(db, request_factory(admin_user), admin_user)

        # The next day's Bud sync reports the same plan, now on a break.
        db.execute(
            "UPDATE public.learner_progress SET status_desc = 'On Break', synced_at = now() WHERE learning_plan_id = %s",
            (plan["learningPlanId"],),
        )
        db.execute(
            """
            SELECT learning_plan_id AS "learningPlanId", apprentice_id AS "apprenticeId",
                   learner_forename AS "learnerForename", learner_surname AS "learnerSurname",
                   learner_email AS "learnerEmail", learner_mobile AS "learnerMobile",
                   learner_reference AS "learnerReference", unique_learner_number AS "uln",
                   start_date AS "startDate", tutor_name AS "tutorName", tutor_id AS "budTutorId",
                   programme_name AS "programmeName", status_desc AS "statusDesc",
                   learning_plan_url AS "learningPlanUrl", synced_at AS "syncedAt"
            FROM public.learner_progress WHERE learning_plan_id = %s
            """,
            (plan["learningPlanId"],),
        )
        refreshed = db.fetchone()

        after = classify_row(db, refreshed, None)
        assert after["match_status"] == "status_change"
        status_change = after["proposed_values"]["statusChange"]
        assert status_change["kind"] == "automatic"
        assert status_change["targetStatus"] == "paused"
        assert status_change["currentStatusDesc"] == "On Break"

    def test_is_idempotent(self, db, learner_factory, bud_row_factory, admin_user, request_factory):
        learner_factory(learner_ref="REF-BACKFILL-IDEMPOTENT", status="active")
        bud_row_factory(learner_reference="REF-BACKFILL-IDEMPOTENT", status_desc="In Progress")

        first = backfill_learner_links(db, request_factory(admin_user), admin_user)
        second = backfill_learner_links(db, request_factory(admin_user), admin_user)
        assert first["createdCount"] == 1
        assert second["createdCount"] == 0

    def test_updates_status_and_writes_an_audit_log(
        self, db, learner_factory, bud_row_factory, admin_user, request_factory,
    ):
        learner_factory(learner_ref="REF-BACKFILL-STATUS", status="active")
        bud_row_factory(learner_reference="REF-BACKFILL-STATUS", status_desc="In Progress")

        backfill_learner_links(db, request_factory(admin_user), admin_user)

        status = get_backfill_status(db)
        assert status["lastSucceededAt"] is not None
        assert status["lastAttemptedAt"] is not None
        assert status["lastError"] is None
        assert status["lastTriggeredBy"] == admin_user["userId"]
        assert status["lastCreatedCount"] >= 1

        db.execute(
            "SELECT * FROM audit_logs WHERE action = 'bud_learner_link_backfill_succeeded' ORDER BY id DESC LIMIT 1"
        )
        log = db.fetchone()
        assert log is not None
        assert json.loads(log["new_value"])["createdCount"] >= 1

    def test_failure_preserves_last_successful_results(self, db, monkeypatch, admin_user, request_factory):
        import pyapp.bud_learner_link_backfill_lib as lib

        good = backfill_learner_links(db, request_factory(admin_user), admin_user)
        status_before = get_backfill_status(db)

        def _boom(cur):
            raise RuntimeError("simulated backfill failure")

        monkeypatch.setattr(lib, "find_backfill_candidates", _boom)

        import pytest

        with pytest.raises(RuntimeError, match="simulated backfill failure"):
            backfill_learner_links(db, request_factory(admin_user), admin_user)

        status_after = get_backfill_status(db)
        assert status_after["lastError"] is not None
        assert "simulated backfill failure" in status_after["lastError"]
        assert status_after["lastSucceededAt"] == status_before["lastSucceededAt"]
        assert status_after["lastCreatedCount"] == status_before["lastCreatedCount"]
        assert status_after["lastAttemptedAt"] >= status_before["lastAttemptedAt"]


class TestFindStatusDrift:
    def _insert_link(self, db, learner_id, plan_id, accepted_bud_status_desc):
        db.execute(
            """
            INSERT INTO bud_learner_link (internal_learner_id, bud_learning_plan_id, accepted_synced_at, accepted_values)
            VALUES (%s, %s, now(), %s)
            """,
            (learner_id, plan_id, json.dumps({"statusDesc": accepted_bud_status_desc, "firstName": "Test"})),
        )

    def test_detects_drift_when_accepted_status_implies_a_different_learner_status(
        self, db, learner_factory,
    ):
        learner = learner_factory(learner_ref="REF-DRIFT-1", status="active")
        self._insert_link(db, learner["id"], "PLAN-DRIFT-1", "On Break")

        drift = find_status_drift(db)
        entry = next(d for d in drift if d["internalLearnerId"] == learner["id"])
        assert entry["currentStatus"] == "active"
        assert entry["acceptedBudStatusDesc"] == "On Break"
        assert entry["budImpliedStatus"] == "paused"

    def test_no_drift_when_accepted_status_matches_current_status(self, db, learner_factory):
        learner = learner_factory(learner_ref="REF-DRIFT-2", status="active")
        self._insert_link(db, learner["id"], "PLAN-DRIFT-2", "In Progress")

        drift = find_status_drift(db)
        assert not any(d["internalLearnerId"] == learner["id"] for d in drift)

    def test_an_unrecognised_accepted_status_is_never_flagged_as_drift(self, db, learner_factory):
        learner = learner_factory(learner_ref="REF-DRIFT-3", status="active")
        self._insert_link(db, learner["id"], "PLAN-DRIFT-3", "Some New Bud Status")

        drift = find_status_drift(db)
        assert not any(d["internalLearnerId"] == learner["id"] for d in drift)

    def test_drift_surfaces_after_a_real_backfill_run(
        self, db, learner_factory, bud_row_factory, admin_user, request_factory,
    ):
        """The actual scenario this diagnostic exists for: a learner's Bud
        status had already moved on before the backfill ever ran, so the
        backfill accepts it as the baseline -- this is how that gets
        surfaced for manual review instead of silently disappearing."""
        learner = learner_factory(learner_ref="REF-DRIFT-4", status="active")
        bud_row_factory(learner_reference="REF-DRIFT-4", status_desc="Withdrawn")

        backfill_learner_links(db, request_factory(admin_user), admin_user)

        drift = find_status_drift(db)
        entry = next(d for d in drift if d["internalLearnerId"] == learner["id"])
        assert entry["budImpliedStatus"] == "withdrawn"


class TestGetRouteIsReadOnly:
    def test_get_route_performs_no_writes(self, db, learner_factory, bud_row_factory, admin_user):
        from pyapp.routers.bud_learner_link_backfill import get_bud_learner_link_backfill_status

        learner_factory(learner_ref="REF-BACKFILL-GET-NO-WRITES", status="active")
        bud_row_factory(learner_reference="REF-BACKFILL-GET-NO-WRITES", status_desc="In Progress")

        db.execute("SELECT count(*) AS n FROM bud_learner_link")
        before = db.fetchone()["n"]

        result = get_bud_learner_link_backfill_status(_session=admin_user)
        assert result["eligibleCount"] >= 1

        db.execute("SELECT count(*) AS n FROM bud_learner_link")
        after = db.fetchone()["n"]
        assert after == before, "GET must never write to bud_learner_link"

    def test_status_drift_get_route_performs_no_writes(self, db, learner_factory, admin_user):
        from pyapp.routers.bud_learner_link_backfill import get_bud_learner_link_status_drift

        learner = learner_factory(learner_ref="REF-DRIFT-GET-NO-WRITES", status="active")
        db.execute(
            """
            INSERT INTO bud_learner_link (internal_learner_id, bud_learning_plan_id, accepted_synced_at, accepted_values)
            VALUES (%s, %s, now(), %s)
            """,
            (learner["id"], "PLAN-DRIFT-GET-NO-WRITES", json.dumps({"statusDesc": "Completed"})),
        )

        db.execute("SELECT count(*) AS n FROM bud_learner_link")
        before = db.fetchone()["n"]

        result = get_bud_learner_link_status_drift(_session=admin_user)
        assert any(d["internalLearnerId"] == learner["id"] for d in result["items"])

        db.execute("SELECT count(*) AS n FROM bud_learner_link")
        after = db.fetchone()["n"]
        assert after == before, "GET must never write to bud_learner_link"
