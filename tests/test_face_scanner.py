import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]

spec = importlib.util.spec_from_file_location(
    "face_verification",
    ROOT / "lambda/face_verification/index.py"
)

face = importlib.util.module_from_spec(spec)
spec.loader.exec_module(face)


class FaceScannerTests(unittest.TestCase):

    def event(self, payload, groups=None, token="access"):
        return {
            "requestContext": {
                "authorizer": {
                    "jwt": {
                        "claims": {
                            "sub": "test-user",
                            "token_use": token,
                            "cognito:groups": groups or ["operadores"]
                        }
                    }
                }
            },
            "body": json.dumps(payload)
        }

    def test_match(self):
        result = face.evaluate_faces({
            "FaceMatches": [{"Similarity": 98.5}],
            "UnmatchedFaces": []
        })
        self.assertTrue(result["verified"])
        self.assertEqual(result["similarity"], 98.5)

    def test_exact_threshold(self):
        result = face.evaluate_faces({
            "FaceMatches": [{"Similarity": 90}],
            "UnmatchedFaces": []
        })
        self.assertTrue(result["verified"])

    def test_below_threshold(self):
        result = face.evaluate_faces({
            "FaceMatches": [{"Similarity": 89.9}],
            "UnmatchedFaces": []
        })
        self.assertFalse(result["verified"])

    def test_no_match(self):
        result = face.evaluate_faces({
            "FaceMatches": [],
            "UnmatchedFaces": [{}]
        })
        self.assertFalse(result["verified"])

    def test_no_faces(self):
        result = face.evaluate_faces({})
        self.assertFalse(result["verified"])

    def test_multiple_faces(self):
        result = face.evaluate_faces({
            "FaceMatches": [
                {"Similarity": 99},
                {"Similarity": 95}
            ]
        })
        self.assertFalse(result["verified"])
        self.assertEqual(
            result["reason"], "SINGLE_FACE_REQUIRED"
        )

    def test_match_with_additional_face(self):
        result = face.evaluate_faces({
            "FaceMatches": [{"Similarity": 99}],
            "UnmatchedFaces": [{}]
        })
        self.assertFalse(result["verified"])

    def test_authentication_required(self):
        result = face.lambda_handler({}, None)
        self.assertEqual(result["statusCode"], 401)

    def test_identity_token_rejected(self):
        result = face.lambda_handler(
            self.event({}, token="id"), None
        )
        self.assertEqual(result["statusCode"], 401)

    def test_role_required(self):
        result = face.lambda_handler(
            self.event({}, ["invitados"]), None
        )
        self.assertEqual(result["statusCode"], 403)

    def test_invalid_plate(self):
        result = face.lambda_handler(
            self.event({"plate": "ABC"}), None
        )
        self.assertEqual(result["statusCode"], 422)

    def test_consent_required(self):
        result = face.lambda_handler(
            self.event({
                "plate": "ABC123",
                "consent": False
            }), None
        )
        self.assertEqual(result["statusCode"], 422)

    def test_image_required(self):
        result = face.lambda_handler(
            self.event({
                "plate": "ABC123",
                "consent": True
            }), None
        )
        self.assertEqual(result["statusCode"], 422)

    def test_invalid_base64(self):
        result = face.lambda_handler(
            self.event({
                "plate": "ABC123",
                "consent": True,
                "image": "invalid!!!"
            }), None
        )
        self.assertEqual(result["statusCode"], 422)

    def test_invalid_image_format(self):
        result = face.lambda_handler(
            self.event({
                "plate": "ABC123",
                "consent": True,
                "image": "aGVsbG8="
            }), None
        )
        self.assertEqual(result["statusCode"], 422)

    def test_plate_normalization(self):
        self.assertEqual(
            face.normalize_plate("abc-123"),
            "ABC123"
        )


if __name__ == "__main__":
    unittest.main()
