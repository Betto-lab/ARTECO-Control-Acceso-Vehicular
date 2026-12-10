import unittest
from unittest.mock import Mock
from test_vehicle_access import VEHICLE_ACCESS as access


class DriverAuthorizationTests(unittest.TestCase):

    def check(self, rows, driver_id=42, reviewed=True):
        db = Mock()

        db.execute_statement.return_value = {
            "columnMetadata": [
                {"name": "id"},
                {"name": "driver_active"},
                {"name": "link_active"}
            ],
            "records": rows
        }

        result = access.check_driver_access(
            db, {}, 7, driver_id, reviewed
        )

        return result, db

    def test_missing_driver(self):
        result, db = self.check([], driver_id=None)
        self.assertEqual(
            result, (False, "DRIVER_REQUIRED", None)
        )
        db.execute_statement.assert_not_called()

    def test_boolean_driver_id_rejected(self):
        result, db = self.check([], driver_id=True)
        self.assertFalse(result[0])
        db.execute_statement.assert_not_called()

    def test_identity_review_required(self):
        result, db = self.check([], reviewed=False)
        self.assertEqual(
            result[1], "IDENTITY_REVIEW_REQUIRED"
        )
        db.execute_statement.assert_not_called()

    def test_driver_not_linked(self):
        result, db = self.check([])
        self.assertEqual(
            result, (False, "DRIVER_NOT_LINKED", None)
        )

    def test_driver_inactive(self):
        result, db = self.check([[
            {"longValue": 42},
            {"booleanValue": False},
            {"booleanValue": True}
        ]])

        self.assertEqual(
            result, (False, "DRIVER_INACTIVE", 42)
        )

    def test_driver_not_authorized(self):
        result, db = self.check([[
            {"longValue": 42},
            {"booleanValue": True},
            {"booleanValue": False}
        ]])

        self.assertEqual(
            result, (False, "DRIVER_NOT_AUTHORIZED", 42)
        )

    def test_authorized_driver(self):
        result, db = self.check([[
            {"longValue": 42},
            {"booleanValue": True},
            {"booleanValue": True}
        ]])

        self.assertEqual(
            result, (True, "ENTRY_ALLOWED", 42)
        )

        params = db.execute_statement.call_args.kwargs[
            "parameters"
        ]

        self.assertIn(
            {"name": "vehicle", "value": {"longValue": 7}},
            params
        )

        self.assertIn(
            {"name": "driver", "value": {"longValue": 42}},
            params
        )


if __name__ == "__main__":
    unittest.main()
