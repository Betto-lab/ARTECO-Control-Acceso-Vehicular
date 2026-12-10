import json
import unittest
from unittest.mock import Mock, patch
from test_face_scanner import face


class FaceEnrollmentTests(unittest.TestCase):

    def setUp(self):
        self.db = Mock()
        self.s3 = Mock()
        self.rekognition = Mock()
        self.sdk = Mock()

        self.sdk.client.side_effect = {
            "s3": self.s3,
            "rekognition": self.rekognition
        }.__getitem__

        self.image = bytes.fromhex("FFD8FF") + b"test"

        self.rekognition.detect_faces.return_value = {
            "FaceDetails": [{}]
        }

        self.s3.put_object.return_value = {
            "VersionId": "test-version"
        }

        self.db.execute_statement.return_value = {
            "numberOfRecordsUpdated": 1
        }

        self.environment = {
            "DB_CLUSTER_ARN": "test-cluster",
            "DB_SECRET_ARN": "test-secret",
            "DB_NAME": "arteco",
            "EVIDENCE_BUCKET": "test-bucket"
        }

    def register(self):
        with patch.dict("os.environ", self.environment):
            return face.register_reference(
                self.db,
                self.sdk,
                "ABC123",
                42,
                self.image,
                "admin-test"
            )

    def test_successful_registration(self):
        result = self.register()

        self.assertEqual(result["statusCode"], 201)

        body = json.loads(result["body"])

        self.assertTrue(body["registered"])
        self.assertEqual(body["driver_id"], 42)
        self.assertEqual(body["validity_hours"], 24)
        self.assertFalse(body["access_authorized"])

        uploaded = self.s3.put_object.call_args.kwargs

        self.assertTrue(uploaded["Key"].startswith(
            "evidence/face-references/drivers/42/"
        ))

        self.assertEqual(uploaded["IfNoneMatch"], "*")

    def test_no_face(self):
        self.rekognition.detect_faces.return_value = {
            "FaceDetails": []
        }

        self.assertEqual(self.register()["statusCode"], 422)
        self.s3.put_object.assert_not_called()

    def test_multiple_faces(self):
        self.rekognition.detect_faces.return_value = {
            "FaceDetails": [{}, {}]
        }

        self.assertEqual(self.register()["statusCode"], 422)
        self.s3.put_object.assert_not_called()

    def test_invalid_image(self):
        self.image = b"invalid"

        self.assertEqual(self.register()["statusCode"], 422)
        self.rekognition.detect_faces.assert_not_called()

    def test_conflict_removes_uploaded_version(self):
        self.db.execute_statement.return_value = {
            "numberOfRecordsUpdated": 0
        }

        self.assertEqual(self.register()["statusCode"], 409)

        key = self.s3.put_object.call_args.kwargs["Key"]

        self.s3.delete_object.assert_called_once_with(
            Bucket="test-bucket",
            Key=key,
            VersionId="test-version"
        )

    def test_requires_versioned_storage(self):
        self.s3.put_object.return_value = {}

        with self.assertRaises(RuntimeError):
            self.register()

        self.db.execute_statement.assert_not_called()

    def test_database_failure(self):
        self.db.execute_statement.side_effect = RuntimeError()

        with self.assertRaises(RuntimeError):
            self.register()

    def test_operator_cannot_register(self):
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
                "action": "register_reference",
                "plate": "ABC123",
                "consent": True
            })
        }

        result = face.lambda_handler(event, None)

        self.assertEqual(result["statusCode"], 403)


if __name__ == "__main__":
    unittest.main()
