"""Offline tests for scripts/sync_inclusion_from_fabric.py: the pure
Fabric-row -> mirror-row transforms (no SQL driver, token service, app or
database needed), plus main()'s --dry-run/write/unresolved-row reporting
behaviour with fetch_fabric_data/write_mirror_rows monkeypatched out."""
import datetime
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import MagicMock, patch

spec = importlib.util.spec_from_file_location(
    "sync_inclusion_from_fabric", Path(__file__).resolve().parents[1] / "sync_inclusion_from_fabric.py"
)
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)

SYNCED_AT = datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc)


class DeriveConcernRowsTests(unittest.TestCase):
    def test_carries_all_fields_through_verbatim(self):
        rows = sync.derive_concern_rows(
            [{
                "bud_concern_id": "concern-1", "learner_reference": "BUD001", "title": "t",
                "description": "d", "severity": "High", "status": "Open", "closed_reason": None,
                "open_actions": 1, "overdue_actions": 0, "completed_actions": 2, "days_concern_open": 10,
                "created_at_source": "2026-01-01", "last_modified_at_source": "2026-01-02",
            }],
            SYNCED_AT,
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["bud_concern_id"], "concern-1")
        self.assertEqual(rows[0]["learner_reference"], "BUD001")
        self.assertEqual(rows[0]["synced_at"], SYNCED_AT)


class DeriveActionRowsTests(unittest.TestCase):
    def _concern_row(self, bud_concern_id="concern-1", learner_reference="BUD001"):
        return {"bud_concern_id": bud_concern_id, "learner_reference": learner_reference}

    def test_inherits_learner_reference_from_parent_concern(self):
        actions = [{
            "bud_action_id": "action-1", "bud_concern_id": "concern-1", "action_description": "Follow up",
            "status": "Open", "due_date": "2026-12-01", "overdue": False,
        }]
        rows, unresolved = sync.derive_action_rows(actions, [self._concern_row()], SYNCED_AT)
        self.assertEqual(unresolved, 0)
        self.assertEqual(rows[0]["learner_reference"], "BUD001")

    def test_action_whose_parent_concern_never_resolved_is_skipped_and_counted(self):
        actions = [{
            "bud_action_id": "action-1", "bud_concern_id": "concern-missing", "action_description": "x",
            "status": "Open", "due_date": None, "overdue": False,
        }]
        rows, unresolved = sync.derive_action_rows(actions, [self._concern_row()], SYNCED_AT)
        self.assertEqual(rows, [])
        self.assertEqual(unresolved, 1)


class DeriveBarrierRowsTests(unittest.TestCase):
    def test_resolved_and_unresolved_rows_are_both_kept(self):
        barriers = [
            {"bud_barrier_id": 1, "learner_reference": "BUD001", "barrier": "Mental Health",
             "created_at_source": "2026-01-01", "last_modified_at_source": "2026-01-02"},
            {"bud_barrier_id": 2, "learner_reference": None, "barrier": "Bereavement",
             "created_at_source": "2026-01-01", "last_modified_at_source": "2026-01-02"},
        ]
        rows, unresolved = sync.derive_barrier_rows(barriers, SYNCED_AT)
        self.assertEqual(len(rows), 2)
        self.assertEqual(unresolved, 1)
        self.assertIsNone(rows[1]["learner_reference"])


class ConnectWithRetryTests(unittest.TestCase):
    def test_succeeds_immediately_with_no_retry_needed(self):
        connection = MagicMock()
        psycopg_module = types.SimpleNamespace(
            connect=MagicMock(return_value=connection), OperationalError=Exception,
        )

        with patch.dict(sys.modules, {"psycopg": psycopg_module}), patch("time.sleep") as sleep_mock:
            result = sync._connect_with_retry("postgresql://fake")

        self.assertIs(result, connection)
        psycopg_module.connect.assert_called_once()
        sleep_mock.assert_not_called()

    def test_retries_a_transient_operational_error_and_then_succeeds(self):
        class FakeOperationalError(Exception):
            pass

        connection = MagicMock()
        psycopg_module = types.SimpleNamespace(
            connect=MagicMock(side_effect=[FakeOperationalError("connection timeout expired"), connection]),
            OperationalError=FakeOperationalError,
        )

        with patch.dict(sys.modules, {"psycopg": psycopg_module}), patch("time.sleep") as sleep_mock:
            result = sync._connect_with_retry("postgresql://fake", attempts=3, delay_seconds=5.0)

        self.assertIs(result, connection)
        self.assertEqual(psycopg_module.connect.call_count, 2)
        sleep_mock.assert_called_once_with(5.0)

    def test_gives_up_and_raises_after_exhausting_all_attempts(self):
        class FakeOperationalError(Exception):
            pass

        psycopg_module = types.SimpleNamespace(
            connect=MagicMock(side_effect=FakeOperationalError("connection timeout expired")),
            OperationalError=FakeOperationalError,
        )

        with patch.dict(sys.modules, {"psycopg": psycopg_module}), patch("time.sleep"):
            with self.assertRaises(FakeOperationalError):
                sync._connect_with_retry("postgresql://fake", attempts=3, delay_seconds=0.01)

        self.assertEqual(psycopg_module.connect.call_count, 3)

    def test_a_non_operational_error_is_never_retried(self):
        class FakeOperationalError(Exception):
            pass

        psycopg_module = types.SimpleNamespace(
            connect=MagicMock(side_effect=ValueError("not a connection problem")),
            OperationalError=FakeOperationalError,
        )

        with patch.dict(sys.modules, {"psycopg": psycopg_module}), patch("time.sleep") as sleep_mock:
            with self.assertRaises(ValueError):
                sync._connect_with_retry("postgresql://fake", attempts=3)

        psycopg_module.connect.assert_called_once()
        sleep_mock.assert_not_called()


class MainTests(unittest.TestCase):
    def _fabric_data(self):
        concerns = [{
            "bud_concern_id": "concern-1", "learner_reference": "BUD001", "title": "t", "description": "d",
            "severity": "High", "status": "Open", "closed_reason": None, "open_actions": 0,
            "overdue_actions": 0, "completed_actions": 0, "days_concern_open": 1,
            "created_at_source": "2026-01-01", "last_modified_at_source": "2026-01-02",
        }]
        actions = [{
            "bud_action_id": "action-1", "bud_concern_id": "concern-1", "action_description": "x",
            "status": "Open", "due_date": None, "overdue": False,
        }]
        barriers = [{
            "bud_barrier_id": 1, "learner_reference": None, "barrier": "Mental Health",
            "created_at_source": "2026-01-01", "last_modified_at_source": "2026-01-02",
        }]
        return concerns, actions, barriers

    def test_dry_run_never_writes(self):
        with patch.object(sync, "fetch_fabric_data", return_value=self._fabric_data()), \
             patch.object(sync, "write_mirror_rows") as write_mock:
            result = sync.main(["--dry-run"])
        self.assertEqual(result, 0)
        write_mock.assert_not_called()

    def test_writes_when_database_url_is_set(self):
        with patch.object(sync, "fetch_fabric_data", return_value=self._fabric_data()), \
             patch.object(sync, "write_mirror_rows") as write_mock, \
             patch.dict(sync.os.environ, {"DATABASE_URL": "postgresql://example.invalid/db"}, clear=False):
            result = sync.main([])
        self.assertEqual(result, 0)
        write_mock.assert_called_once()

    def test_missing_database_url_fails_loudly_rather_than_silently_skipping(self):
        with patch.object(sync, "fetch_fabric_data", return_value=self._fabric_data()), \
             patch.object(sync, "write_mirror_rows") as write_mock, \
             patch.dict(sync.os.environ, {}, clear=True):
            result = sync.main([])
        self.assertEqual(result, 1)
        write_mock.assert_not_called()

    def test_fabric_read_failure_fails_loudly(self):
        with patch.object(sync, "fetch_fabric_data", side_effect=RuntimeError("connection refused")):
            result = sync.main(["--dry-run"])
        self.assertEqual(result, 1)


if __name__ == "__main__":
    unittest.main()
