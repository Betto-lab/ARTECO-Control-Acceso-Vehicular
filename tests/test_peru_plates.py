import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]


def load(name):
    path = ROOT / "lambda" / name / "index.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PeruPlateTests(unittest.TestCase):

    def setUp(self):
        self.vehicle = load("vehicle_access")
        self.scanner = load("plate_recognition")

    def check_plate(self, value, expected):
        for module in (self.vehicle, self.scanner):
            self.assertEqual(
                module.normalize_plate(value), expected
            )

    def test_standard_plate(self):
        self.check_plate("ABC-123", "ABC123")

    def test_lowercase_plate(self):
        self.check_plate("abc-123", "ABC123")

    def test_alphanumeric_prefix(self):
        self.check_plate("T3A-123", "T3A123")

    def test_legacy_plate(self):
        self.check_plate("AB-1234", "AB1234")

    def test_legacy_motorcycle(self):
        self.check_plate("1234-AT", "1234AT")

    def test_new_motorcycle(self):
        self.check_plate("TAB-1234", "TAB1234")

    def test_special_plate(self):
        self.check_plate("EPA-123", "EPA123")

    def test_invalid_formats(self):
        for plate in (
            "ABCDE", "ABCDEF", "123456",
            "ABC--123", "A-BC123",
            "ABC@123", "ABC12345", "A"
        ):
            with self.subTest(plate=plate):
                self.check_plate(plate, "")

    def test_ocr_ignores_unrelated_text(self):
        result = self.scanner.select_plate([
            {"Type": "LINE", "DetectedText": "PERU",
             "Confidence": 99},
            {"Type": "LINE", "DetectedText": "ABC-123",
             "Confidence": 96}
        ])

        self.assertEqual(result["plate"], "ABC123")

    def test_ocr_accepts_space(self):
        result = self.scanner.select_plate([
            {"Type": "LINE", "DetectedText": "ABC 123",
             "Confidence": 98}
        ])

        self.assertEqual(result["plate"], "ABC123")

    def test_ocr_ambiguous_plate(self):
        result = self.scanner.select_plate([
            {"Type": "LINE", "DetectedText": "ABC-123",
             "Confidence": 98},
            {"Type": "LINE", "DetectedText": "XYZ-456",
             "Confidence": 97}
        ])

        self.assertIsNone(result)

    def test_scanner_requires_authentication(self):
        result = self.scanner.lambda_handler({}, None)
        self.assertEqual(result["statusCode"], 401)

    def test_scanner_requires_role(self):
        event = {
            "requestContext": {
                "authorizer": {
                    "jwt": {
                        "claims": {
                            "sub": "test-user",
                            "token_use": "access"
                        }
                    }
                }
            }
        }

        result = self.scanner.lambda_handler(event, None)
        self.assertEqual(result["statusCode"], 403)


if __name__ == "__main__":
    unittest.main()
