"""inclusionConcernSeverity: a small flag/badge next to a learner's name on
the Learners directory and the attendance register, mirroring
functionalSkillsSubjects (see test_functional_skills_flag.py). Deliberately
visible to every user regardless of the canViewInclusionData grant that
gates the rest of Inclusion data (see auth.require_inclusion_access's own
docstring) -- it only flags that a learner has an open concern and how
severe, never what it is. Backed by inclusion_lib.inclusion_concern_severity_sql,
wired unconditionally into learners_query.LEARNERS_WITH_NAMES_SELECT and
routers/attendance.py's register/expected-learners queries."""
import datetime

import pytest

from pyapp.routers.attendance import AttendanceSessionInput, create_attendance_session, get_attendance_session, get_session_expected_learners
from pyapp.routers.learners import get_learner, list_learners


@pytest.fixture
def concern_factory(db):
    created_ids = []

    def make(**overrides) -> dict:
        defaults = dict(
            bud_concern_id=f"concern-{len(created_ids)}",
            learner_reference="UNMATCHED-REF",
            title="A concern",
            description="Some free text",
            severity="Medium",
            status="Open",
            closed_reason=None,
            open_actions=0,
            overdue_actions=0,
            completed_actions=0,
            days_concern_open=5,
            created_at_source="2026-10-01T00:00:00Z",
            last_modified_at_source="2026-10-02T00:00:00Z",
            synced_at="2026-11-01T00:00:00Z",
        )
        defaults.update(overrides)
        db.execute(
            """
            INSERT INTO bud_inclusion_concern
                (bud_concern_id, learner_reference, title, description, severity, status, closed_reason,
                 open_actions, overdue_actions, completed_actions, days_concern_open,
                 created_at_source, last_modified_at_source, synced_at)
            VALUES (%(bud_concern_id)s, %(learner_reference)s, %(title)s, %(description)s, %(severity)s,
                    %(status)s, %(closed_reason)s, %(open_actions)s, %(overdue_actions)s,
                    %(completed_actions)s, %(days_concern_open)s, %(created_at_source)s,
                    %(last_modified_at_source)s, %(synced_at)s)
            RETURNING id
            """,
            defaults,
        )
        concern_id = db.fetchone()["id"]
        created_ids.append(concern_id)
        return {"id": concern_id, **defaults}

    yield make

    for concern_id in created_ids:
        db.execute("DELETE FROM bud_inclusion_concern WHERE id = %s", (concern_id,))


class TestInclusionConcernSeverityOnLearnerLists:
    def test_null_for_a_learner_with_no_open_concern(self, db, admin_user, learner_factory):
        learner = learner_factory()
        result = list_learners(search=learner["learner_ref"], session=admin_user)
        assert result["items"][0]["inclusionConcernSeverity"] is None

    def test_shows_severity_of_an_open_concern(self, db, admin_user, learner_factory, concern_factory):
        learner = learner_factory()
        concern_factory(learner_reference=learner["learner_ref"], severity="High", status="Open")

        result = list_learners(search=learner["learner_ref"], session=admin_user)
        assert result["items"][0]["inclusionConcernSeverity"] == "High"

    def test_visible_to_a_tutor_with_no_inclusion_data_grant(
        self, db, tutor_factory, learner_factory, concern_factory,
    ):
        # The flag is deliberately NOT gated by canViewInclusionData -- it
        # only says a concern exists and how severe, never what it is.
        tutor = tutor_factory()
        learner = learner_factory(tutor_id=tutor["tutorId"])
        concern_factory(learner_reference=learner["learner_ref"], severity="High", status="Open")

        result = list_learners(search=learner["learner_ref"], session=tutor["session"])
        assert result["items"][0]["inclusionConcernSeverity"] == "High"

    def test_a_closed_concern_does_not_show(self, db, admin_user, learner_factory, concern_factory):
        learner = learner_factory()
        concern_factory(learner_reference=learner["learner_ref"], severity="High", status="Closed")

        result = list_learners(search=learner["learner_ref"], session=admin_user)
        assert result["items"][0]["inclusionConcernSeverity"] is None

    def test_the_worst_severity_wins_among_several_open_concerns(
        self, db, admin_user, learner_factory, concern_factory,
    ):
        learner = learner_factory()
        concern_factory(learner_reference=learner["learner_ref"], severity="Low", status="Open")
        concern_factory(learner_reference=learner["learner_ref"], severity="High", status="Open")
        concern_factory(learner_reference=learner["learner_ref"], severity="Medium", status="Open")

        result = list_learners(search=learner["learner_ref"], session=admin_user)
        assert result["items"][0]["inclusionConcernSeverity"] == "High"

    def test_get_learner_also_shows_it(self, db, admin_user, learner_factory, concern_factory):
        learner = learner_factory()
        concern_factory(learner_reference=learner["learner_ref"], severity="High", status="Open")

        result = get_learner(learner["id"], session=admin_user)
        assert result["inclusionConcernSeverity"] == "High"


class TestInclusionConcernSeverityOnRegisterRoster:
    def test_shows_on_the_register_and_expected_learners_endpoints(
        self, db, admin_user, request_factory, cohort_factory, learner_factory, concern_factory,
    ):
        cohort = cohort_factory()
        learner = learner_factory(cohort_id=cohort["id"], start_date="2026-01-01")
        concern_factory(learner_reference=learner["learner_ref"], severity="High", status="Open")

        session = create_attendance_session(
            AttendanceSessionInput(
                cohortId=cohort["id"], sessionDate=datetime.date(2026, 2, 1),
                plannedStartTime="09:00", plannedEndTime="16:00", plannedDurationHours=7,
                title="Session",
            ),
            request_factory(), admin_user,
        )

        register = get_attendance_session(session["id"], admin_user)
        assert register["entries"][0]["inclusionConcernSeverity"] == "High"

        expected = get_session_expected_learners(session["id"], admin_user)
        assert expected[0]["inclusionConcernSeverity"] == "High"

        db.execute("DELETE FROM session_expected_learners WHERE session_id = %s", (session["id"],))
        db.execute("DELETE FROM attendance_sessions WHERE id = %s", (session["id"],))
