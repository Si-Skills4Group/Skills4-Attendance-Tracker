"""Bud Inclusion data read access: concerns, their actions, and application
barriers. Mirror tables are seeded directly (bypassing the sync script,
which is tested separately against mocked Fabric rows), proving the query/
filter/pagination logic in pyapp/inclusion_lib.py in isolation."""
import pytest
from fastapi import HTTPException

from pyapp import inclusion_lib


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
        db.execute("SELECT bud_concern_id FROM bud_inclusion_concern WHERE id = %s", (concern_id,))
        row = db.fetchone()
        if row:
            db.execute("DELETE FROM bud_inclusion_concern_action WHERE bud_concern_id = %s", (row["bud_concern_id"],))
        db.execute("DELETE FROM bud_inclusion_concern WHERE id = %s", (concern_id,))


@pytest.fixture
def barrier_factory(db):
    created_ids = []

    def make(**overrides) -> dict:
        defaults = dict(
            bud_barrier_id=10000 + len(created_ids),
            learner_reference="UNMATCHED-REF",
            barrier="Mental Health",
            created_at_source="2026-10-01T00:00:00Z",
            last_modified_at_source="2026-10-02T00:00:00Z",
            synced_at="2026-11-01T00:00:00Z",
        )
        defaults.update(overrides)
        db.execute(
            """
            INSERT INTO bud_inclusion_application_barrier
                (bud_barrier_id, learner_reference, barrier, created_at_source, last_modified_at_source, synced_at)
            VALUES (%(bud_barrier_id)s, %(learner_reference)s, %(barrier)s, %(created_at_source)s,
                    %(last_modified_at_source)s, %(synced_at)s)
            RETURNING id
            """,
            defaults,
        )
        barrier_id = db.fetchone()["id"]
        created_ids.append(barrier_id)
        return {"id": barrier_id, **defaults}

    yield make

    for barrier_id in created_ids:
        db.execute("DELETE FROM bud_inclusion_application_barrier WHERE id = %s", (barrier_id,))


class TestListConcerns:
    def test_resolves_learner_name_and_cohort(self, db, concern_factory, learner_factory, cohort_factory):
        cohort = cohort_factory()
        learner = learner_factory(cohort_id=cohort["id"])
        concern_factory(learner_reference=learner["learner_ref"])

        result = inclusion_lib.list_concerns(db, learner["learner_ref"], None, None, None, 1, 25)
        assert result["total"] == 1
        item = result["items"][0]
        assert item["learnerName"] == f"{learner['first_name']} {learner['last_name']}"
        assert item["cohortName"] == cohort["name"]

    def test_unmatched_learner_still_lists_with_null_learner_fields(self, db, concern_factory):
        concern_factory(learner_reference="TOTALLY-UNMATCHED")
        result = inclusion_lib.list_concerns(db, "TOTALLY-UNMATCHED", None, None, None, 1, 25)
        assert result["total"] == 1
        assert result["items"][0]["learnerName"] is None

    def test_filters_by_status_and_severity(self, db, concern_factory):
        concern_factory(learner_reference="REF-A", status="Open", severity="High")
        concern_factory(learner_reference="REF-A", status="Closed", severity="Low")

        open_only = inclusion_lib.list_concerns(db, "REF-A", None, "Open", None, 1, 25)
        assert open_only["total"] == 1
        assert open_only["items"][0]["status"] == "Open"

        high_only = inclusion_lib.list_concerns(db, "REF-A", None, None, "High", 1, 25)
        assert high_only["total"] == 1
        assert high_only["items"][0]["severity"] == "High"

    def test_filters_by_cohort(self, db, concern_factory, learner_factory, cohort_factory):
        cohort_a = cohort_factory()
        cohort_b = cohort_factory()
        learner_a = learner_factory(cohort_id=cohort_a["id"])
        learner_b = learner_factory(cohort_id=cohort_b["id"])
        concern_factory(learner_reference=learner_a["learner_ref"])
        concern_factory(learner_reference=learner_b["learner_ref"])

        result = inclusion_lib.list_concerns(db, None, cohort_a["id"], None, None, 1, 25)
        assert result["total"] == 1
        assert result["items"][0]["learnerReference"] == learner_a["learner_ref"]

    def test_pagination(self, db, concern_factory):
        for _ in range(3):
            concern_factory(learner_reference="REF-PAGE")
        page1 = inclusion_lib.list_concerns(db, "REF-PAGE", None, None, None, 1, 2)
        page2 = inclusion_lib.list_concerns(db, "REF-PAGE", None, None, None, 2, 2)
        assert page1["total"] == 3
        assert len(page1["items"]) == 2
        assert len(page2["items"]) == 1


class TestGetConcernAndActions:
    def test_get_concern_not_found_is_404(self, db):
        with pytest.raises(HTTPException) as exc:
            inclusion_lib.get_concern(db, 999_999_999)
        assert exc.value.status_code == 404

    def test_actions_scoped_to_their_own_concern(self, db, concern_factory):
        concern_a = concern_factory(learner_reference="REF-A")
        concern_b = concern_factory(learner_reference="REF-B")
        db.execute(
            """
            INSERT INTO bud_inclusion_concern_action
                (bud_action_id, bud_concern_id, learner_reference, action_description, status, due_date,
                 overdue, synced_at)
            VALUES ('action-1', %s, 'REF-A', 'Follow up', 'Open', '2026-12-01', false, now())
            """,
            (concern_a["bud_concern_id"],),
        )
        db.execute(
            """
            INSERT INTO bud_inclusion_concern_action
                (bud_action_id, bud_concern_id, learner_reference, action_description, status, due_date,
                 overdue, synced_at)
            VALUES ('action-2', %s, 'REF-B', 'Other follow up', 'Open', '2026-12-02', false, now())
            """,
            (concern_b["bud_concern_id"],),
        )

        result = inclusion_lib.list_concern_actions(db, concern_a["id"])
        assert len(result["items"]) == 1
        assert result["items"][0]["actionDescription"] == "Follow up"

    def test_actions_for_concern_not_found_is_404(self, db):
        with pytest.raises(HTTPException) as exc:
            inclusion_lib.list_concern_actions(db, 999_999_999)
        assert exc.value.status_code == 404


class TestListApplicationBarriers:
    def test_resolves_learner_name_when_matched(self, db, barrier_factory, learner_factory):
        learner = learner_factory()
        barrier_factory(learner_reference=learner["learner_ref"])

        result = inclusion_lib.list_application_barriers(db, learner["learner_ref"], None, 1, 25)
        assert result["total"] == 1
        assert result["items"][0]["learnerName"] == f"{learner['first_name']} {learner['last_name']}"

    def test_null_learner_reference_is_a_legitimate_unresolved_row(self, db, barrier_factory):
        barrier_factory(learner_reference=None, barrier="Financial Difficulties")
        result = inclusion_lib.list_application_barriers(db, None, "Financial Difficulties", 1, 25)
        assert result["total"] == 1
        assert result["items"][0]["learnerReference"] is None
        assert result["items"][0]["learnerName"] is None

    def test_filters_by_barrier_type(self, db, barrier_factory):
        barrier_factory(learner_reference="REF-X", barrier="Mental Health")
        barrier_factory(learner_reference="REF-X", barrier="Bereavement")
        result = inclusion_lib.list_application_barriers(db, "REF-X", "Bereavement", 1, 25)
        assert result["total"] == 1
        assert result["items"][0]["barrier"] == "Bereavement"
