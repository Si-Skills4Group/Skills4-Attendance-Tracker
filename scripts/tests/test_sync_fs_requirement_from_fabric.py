"""Offline fault injection: no SQL driver, token service, app or database
needed -- mirrors scripts/tests/test_fabric_probe.py's exact pattern."""
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import MagicMock, patch

spec = importlib.util.spec_from_file_location(
    "sync_fs_requirement_from_fabric",
    Path(__file__).resolve().parents[1] / "sync_fs_requirement_from_fabric.py",
)
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


def _fabric_row(learner_reference, functional_skill, status, status_category, progress_ratio=None, ingested_at="2026-11-25T21:42:57"):
    return {
        "learner_reference": learner_reference,
        "functional_skill": functional_skill,
        "functional_skill_status": status,
        "_status_category": status_category,
        "_progress_ratio": progress_ratio,
        "_ingested_at": ingested_at,
    }


class SubjectLevelDerivationTests(unittest.TestCase):
    def test_maths_level_1(self):
        self.assertEqual(sync._derive_subject_level("Maths - Level 1"), ("math", 1))

    def test_english_level_2(self):
        self.assertEqual(sync._derive_subject_level("English - Level 2"), ("english", 2))

    def test_unrecognised_shape_raises(self):
        with self.assertRaises(sync.SyncError):
            sync._derive_subject_level("Functional Skills ICT")

    def test_unrecognised_subject_raises(self):
        with self.assertRaises(sync.SyncError):
            sync._derive_subject_level("Science - Level 1")

    def test_non_numeric_level_raises(self):
        with self.assertRaises(sync.SyncError):
            sync._derive_subject_level("Maths - Level Two")

    def test_none_value_raises(self):
        with self.assertRaises(sync.SyncError):
            sync._derive_subject_level(None)


class DeriveMirrorRowsTests(unittest.TestCase):
    def test_passes_through_status_category_and_progress_ratio_verbatim(self):
        rows = [
            _fabric_row("PLAN-1", "Maths - Level 1", "Exempt", "exempt"),
            _fabric_row("PLAN-1", "Maths - Level 2", "54%", "percentage", 0.54),
        ]
        mirror_rows = sync.derive_mirror_rows(rows)
        self.assertEqual(len(mirror_rows), 2)
        self.assertEqual(mirror_rows[0], {
            "learner_reference": "PLAN-1", "functional_skill": "Maths - Level 1",
            "subject": "math", "level": 1,
            "functional_skill_status": "Exempt", "status_category": "exempt",
            "progress_ratio": None, "synced_at": "2026-11-25T21:42:57",
        })
        self.assertEqual(mirror_rows[1]["progress_ratio"], 0.54)
        self.assertEqual(mirror_rows[1]["status_category"], "percentage")

    def test_uses_source_ingested_at_as_synced_at_never_invents_one(self):
        rows = [_fabric_row("PLAN-1", "English - Level 1", "Complete", "complete", ingested_at="2026-11-20T06:30:00")]
        mirror_rows = sync.derive_mirror_rows(rows)
        self.assertEqual(mirror_rows[0]["synced_at"], "2026-11-20T06:30:00")

    def test_a_malformed_row_raises_and_stops_the_whole_batch(self):
        rows = [
            _fabric_row("PLAN-1", "Maths - Level 1", "Exempt", "exempt"),
            _fabric_row("PLAN-2", "Functional Skills ICT", "Exempt", "exempt"),
        ]
        with self.assertRaises(sync.SyncError):
            sync.derive_mirror_rows(rows)

    def test_an_unmapped_achieved_row_is_remapped_to_complete(self):
        rows = [_fabric_row("PLAN-1", "English - Level 2", "Achieved", "unmapped")]
        mirror_rows = sync.derive_mirror_rows(rows)
        self.assertEqual(mirror_rows[0]["status_category"], "complete")

    def test_an_unmapped_row_with_an_unrecognised_status_falls_back_to_unknown(self):
        rows = [_fabric_row("PLAN-1", "English - Level 2", "NoAchieve", "unmapped")]
        mirror_rows = sync.derive_mirror_rows(rows)
        self.assertEqual(mirror_rows[0]["status_category"], "unknown")


def _fake_modules(cursor_rows, token="fake-token"):
    cursor = MagicMock()
    cursor.fetchall.return_value = cursor_rows
    connection = MagicMock()
    connection.cursor.return_value = cursor
    pyodbc_module = types.SimpleNamespace(connect=MagicMock(return_value=connection))

    credential_instance = MagicMock()
    credential_instance.get_token.return_value = MagicMock(token=token)
    azure_identity_module = types.SimpleNamespace(DefaultAzureCredential=MagicMock(return_value=credential_instance))

    return pyodbc_module, azure_identity_module, connection, cursor


class FetchFabricRowsTests(unittest.TestCase):
    def test_connects_with_odbc_driver_18_and_injects_the_token(self):
        raw_rows = [tuple(_fabric_row("PLAN-1", "Maths - Level 1", "Exempt", "exempt").values())]
        pyodbc_module, azure_identity_module, connection, cursor = _fake_modules(raw_rows)

        with patch.dict(sys.modules, {"pyodbc": pyodbc_module, "azure.identity": azure_identity_module}):
            rows = sync.fetch_fabric_rows()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["learner_reference"], "PLAN-1")

        args, kwargs = pyodbc_module.connect.call_args
        self.assertIn("DRIVER={ODBC Driver 18 for SQL Server}", args[0])
        self.assertIn(sync.SERVER, args[0])
        self.assertIn(sync.DATABASE, args[0])
        self.assertIn(1256, kwargs["attrs_before"])
        packed = kwargs["attrs_before"][1256]
        self.assertEqual(packed[4:].decode("utf-16-le"), "fake-token")
        self.assertEqual(int.from_bytes(packed[:4], "little"), len(packed) - 4)
        connection.close.assert_called_once()

    def test_connection_is_closed_even_if_the_query_fails(self):
        pyodbc_module, azure_identity_module, connection, cursor = _fake_modules([])
        cursor.execute.side_effect = RuntimeError("boom")

        with patch.dict(sys.modules, {"pyodbc": pyodbc_module, "azure.identity": azure_identity_module}):
            with self.assertRaises(RuntimeError):
                sync.fetch_fabric_rows()

        connection.close.assert_called_once()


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


class WriteMirrorRowsTests(unittest.TestCase):
    def test_deletes_then_bulk_inserts_in_one_transaction(self):
        cursor = MagicMock()
        connection = MagicMock()
        connection.cursor.return_value.__enter__.return_value = cursor
        connection.__enter__.return_value = connection
        psycopg_module = types.SimpleNamespace(connect=MagicMock(return_value=connection))

        mirror_rows = [{
            "learner_reference": "PLAN-1", "functional_skill": "Maths - Level 1",
            "subject": "math", "level": 1, "functional_skill_status": "Exempt",
            "status_category": "exempt", "progress_ratio": None, "synced_at": "2026-11-25T21:42:57",
        }]

        with patch.dict(sys.modules, {"psycopg": psycopg_module}):
            sync.write_mirror_rows("postgresql://fake", mirror_rows)

        psycopg_module.connect.assert_called_once_with("postgresql://fake", autocommit=False, connect_timeout=10)
        delete_call = cursor.execute.call_args_list[0]
        self.assertIn("DELETE FROM bud_functional_skill_progress", delete_call.args[0])
        cursor.executemany.assert_called_once()
        self.assertIn("INSERT INTO bud_functional_skill_progress", cursor.executemany.call_args.args[0])
        connection.commit.assert_called_once()

    def test_an_empty_batch_still_deletes_but_skips_the_insert(self):
        cursor = MagicMock()
        connection = MagicMock()
        connection.cursor.return_value.__enter__.return_value = cursor
        connection.__enter__.return_value = connection
        psycopg_module = types.SimpleNamespace(connect=MagicMock(return_value=connection))

        with patch.dict(sys.modules, {"psycopg": psycopg_module}):
            sync.write_mirror_rows("postgresql://fake", [])

        cursor.execute.assert_called_once()
        cursor.executemany.assert_not_called()
        connection.commit.assert_called_once()


class MainTests(unittest.TestCase):
    def test_dry_run_never_touches_postgres(self):
        raw_rows = [tuple(_fabric_row("PLAN-1", "Maths - Level 1", "Exempt", "exempt").values())]
        pyodbc_module, azure_identity_module, *_ = _fake_modules(raw_rows)
        psycopg_module = types.SimpleNamespace(connect=MagicMock())

        with patch.dict(sys.modules, {"pyodbc": pyodbc_module, "azure.identity": azure_identity_module, "psycopg": psycopg_module}):
            exit_code = sync.main(["--dry-run"])

        self.assertEqual(exit_code, 0)
        psycopg_module.connect.assert_not_called()

    def test_missing_database_url_without_dry_run_fails_without_writing(self):
        raw_rows = [tuple(_fabric_row("PLAN-1", "Maths - Level 1", "Exempt", "exempt").values())]
        pyodbc_module, azure_identity_module, *_ = _fake_modules(raw_rows)
        psycopg_module = types.SimpleNamespace(connect=MagicMock())

        with patch.dict(sys.modules, {"pyodbc": pyodbc_module, "azure.identity": azure_identity_module, "psycopg": psycopg_module}), \
             patch.dict(sync.os.environ, {}, clear=True):
            exit_code = sync.main([])

        self.assertEqual(exit_code, 1)
        psycopg_module.connect.assert_not_called()

    def test_a_malformed_fabric_row_fails_the_whole_run_without_writing(self):
        raw_rows = [tuple(_fabric_row("PLAN-1", "Functional Skills ICT", "Exempt", "exempt").values())]
        pyodbc_module, azure_identity_module, *_ = _fake_modules(raw_rows)
        psycopg_module = types.SimpleNamespace(connect=MagicMock())

        with patch.dict(sys.modules, {"pyodbc": pyodbc_module, "azure.identity": azure_identity_module, "psycopg": psycopg_module}):
            exit_code = sync.main([])

        self.assertEqual(exit_code, 1)
        psycopg_module.connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
