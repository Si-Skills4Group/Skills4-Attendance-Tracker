"""inclusionConcernSeverity: a small flag/badge next to a learner's name on
the Learners directory, mirroring functionalSkillsSubjects (see
test_functional_skills_flag.py) -- except gated behind the same per-user
canViewInclusionData grant as the rest of the Inclusion data routes (see
auth.require_inclusion_access's own docstring), since even just a severity
level reveals the presence of a safeguarding concern. Backed by
inclusion_lib.inclusion_concern_severity_sql, wired into
learners_query.learners_with_names_select and only switched on for a
session auth.session_can_view_inclusion_data confirms holds the grant."""
import pytest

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


def _grant_inclusion_access(db, session):
    db.execute("UPDATE users SET can_view_inclusion_data = true WHERE id = %s", (session["userId"],))


class TestInclusionConcernSeverityOnLearnerLists:
    def test_null_for_a_learner_with_no_open_concern(self, db, admin_user, learner_factory):
        _grant_inclusion_access(db, admin_user)
        learner = learner_factory()
        result = list_learners(search=learner["learner_ref"], session=admin_user)
        assert result["items"][0]["inclusionConcernSeverity"] is None

    def test_shows_severity_of_an_open_concern_when_granted(
        self, db, admin_user, learner_factory, concern_factory,
    ):
        _grant_inclusion_access(db, admin_user)
        learner = learner_factory()
        concern_factory(learner_reference=learner["learner_ref"], severity="High", status="Open")

        result = list_learners(search=learner["learner_ref"], session=admin_user)
        assert result["items"][0]["inclusionConcernSeverity"] == "High"

    def test_hidden_from_a_session_without_the_grant(
        self, db, admin_user, learner_factory, concern_factory,
    ):
        # admin_user has no canViewInclusionData grant by default -- a plain
        # admin role must not see this just by listing learners.
        learner = learner_factory()
        concern_factory(learner_reference=learner["learner_ref"], severity="High", status="Open")

        result = list_learners(search=learner["learner_ref"], session=admin_user)
        assert result["items"][0]["inclusionConcernSeverity"] is None

    def test_a_closed_concern_does_not_show(self, db, admin_user, learner_factory, concern_factory):
        _grant_inclusion_access(db, admin_user)
        learner = learner_factory()
        concern_factory(learner_reference=learner["learner_ref"], severity="High", status="Closed")

        result = list_learners(search=learner["learner_ref"], session=admin_user)
        assert result["items"][0]["inclusionConcernSeverity"] is None

    def test_the_worst_severity_wins_among_several_open_concerns(
        self, db, admin_user, learner_factory, concern_factory,
    ):
        _grant_inclusion_access(db, admin_user)
        learner = learner_factory()
        concern_factory(learner_reference=learner["learner_ref"], severity="Low", status="Open")
        concern_factory(learner_reference=learner["learner_ref"], severity="High", status="Open")
        concern_factory(learner_reference=learner["learner_ref"], severity="Medium", status="Open")

        result = list_learners(search=learner["learner_ref"], session=admin_user)
        assert result["items"][0]["inclusionConcernSeverity"] == "High"

    def test_get_learner_respects_the_same_grant(
        self, db, admin_user, learner_factory, concern_factory,
    ):
        learner = learner_factory()
        concern_factory(learner_reference=learner["learner_ref"], severity="High", status="Open")

        denied = get_learner(learner["id"], session=admin_user)
        assert denied["inclusionConcernSeverity"] is None

        _grant_inclusion_access(db, admin_user)
        allowed = get_learner(learner["id"], session=admin_user)
        assert allowed["inclusionConcernSeverity"] == "High"
