import json
import sys
import unittest
from unittest.mock import Mock, patch
from test_face_scanner import face


class FaceRemovalTests(unittest.TestCase):

    def setUp(self):
        self.db = Mock()
        self.s3 = Mock()
        self.sdk = Mock()

        self.sdk.client.side_effect = {
            "rds-data": self.db,
            "s3": self.s3
        }.__getitem__

        self.key = (
            "evidence/face-references/drivers/42/"
            + "a" * 32 + ".jpg"
        )

        self.payload = {
            "document_type": "DNI",
            "document_number": "12345678"
        }

        self.environment = {
            "DB_CLUSTER_ARN": "test-cluster",
            "DB_SECRET_ARN": "test-secret",
            "DB_NAME": "arteco",
            "EVIDENCE_BUCKET": "test-bucket"
        }

    def rows(self, deleted=False):
        return {"records": [[
            {"longValue": 42},
            {"stringValue": self.key},
            {"stringValue": "version-test"},
            {"booleanValue": deleted}
        ]]}

    def revoke(self):
        with patch.dict(sys.modules, {"boto3": self.sdk}):
            with patch.dict("os.environ", self.environment):
                return face.revoke_reference(
                    self.payload, "ABC123", "admin-test"
                )

    def test_delete_exact_version(self):
        self.db.execute_statement.side_effect = [
            self.rows(),
            {"numberOfRecordsUpdated": 1}
        ]

        result = self.revoke()

        self.assertEqual(result["statusCode"], 200)

        self.s3.delete_object.assert_called_once_with(
            Bucket="test-bucket",
            Key=self.key,
            VersionId="version-test"
        )

        self.assertTrue(json.loads(result["body"])["deleted"])

    def test_reference_already_deleted(self):
        self.db.execute_statement.return_value = self.rows(True)

        self.assertEqual(self.revoke()["statusCode"], 200)

        self.s3.delete_object.assert_not_called()

    def test_reference_not_found(self):
        self.db.execute_statement.return_value = {"records": []}

        self.assertEqual(self.revoke()["statusCode"], 404)

        self.s3.delete_object.assert_not_called()

    def test_invalid_reference_key(self):
        self.key = "uploads/private-file.jpg"

        self.db.execute_statement.return_value = self.rows()

        with self.assertRaises(RuntimeError):
            self.revoke()

        self.s3.delete_object.assert_not_called()

    def test_storage_failure(self):
        self.db.execute_statement.return_value = self.rows()

        self.s3.delete_object.side_effect = RuntimeError()

        with self.assertRaises(RuntimeError):
            self.revoke()

        self.assertEqual(self.db.execute_statement.call_count, 1)

    def test_operator_cannot_revoke(self):
        event = {
            "requestContext": {
                "authorizer": {
                    "jwt": {
                        "claims": {
                            "sub": "operator-test",
                            "token_use": "access",
                            "cognito:groups": ["operadores"]
                        }
                    }
                }
            },
            "body": json.dumps({
                "action": "revoke_reference",
                "plate": "ABC123",
                **self.payload
            })
        }

        result = face.lambda_handler(event, None)

        self.assertEqual(result["statusCode"], 403)


if __name__ == "__main__":
    unittest.main()
