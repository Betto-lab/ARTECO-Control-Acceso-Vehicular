import unittest
from unittest.mock import Mock, patch
from test_vehicle_access import VEHICLE_ACCESS as access


class SchemaIntegrityTests(unittest.TestCase):

    def test_null_value(self):
        self.assertIsNone(access._value({"isNull": True}))

    def test_boolean_false_preserved(self):
        self.assertIs(access._value({"booleanValue": False}), False)

    def test_missing_driver_migration(self):
        result = {
            "columnMetadata": [{"name": "version"}],
            "records": [
                [{"stringValue": "001_schema.sql"}],
                [{"stringValue": "002_audit_idempotency.sql"}]
            ]
        }

        with patch.object(access, "_schema_ready", False):
            with patch.object(access, "_execute", return_value=result):
                with self.assertRaises(RuntimeError):
                    access._ensure_schema(Mock(), {})

                self.assertFalse(access._schema_ready)

    def test_complete_schema(self):
        result = {
            "columnMetadata": [{"name": "version"}],
            "records": [
                [{"stringValue": "001_schema.sql"}],
                [{"stringValue": "002_audit_idempotency.sql"}],
                [{"stringValue": "003_drivers.sql"}]
            ]
        }

        with patch.object(access, "_schema_ready", False):
            with patch.object(access, "_execute", return_value=result):
                access._ensure_schema(Mock(), {})

                self.assertTrue(access._schema_ready)


if __name__ == "__main__":
    unittest.main()
