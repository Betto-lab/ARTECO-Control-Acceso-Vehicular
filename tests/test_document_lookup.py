import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "document_lookup",
    Path(__file__).parents[1] / "lambda/document_lookup/index.py"
)

lookup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lookup)


class DocumentLookupTests(unittest.TestCase):

    def event(self, body, role="administradores"):
        return {
            "requestContext": {
                "authorizer": {
                    "jwt": {
                        "claims": {
                            "sub": "test-admin",
                            "token_use": "access",
                            "cognito:groups": [role]
                        }
                    }
                }
            },
            "body": json.dumps(body)
        }

    def test_valid_dni(self):
        self.assertTrue(
            lookup.validate_document("DNI", "12345678")
        )

    def test_valid_ce(self):
        self.assertTrue(
            lookup.validate_document("CE", "001234567")
        )

    def test_invalid_document(self):
        self.assertFalse(
            lookup.validate_document("DNI", "ABC12345")
        )

    def test_invalid_length(self):
        self.assertFalse(
            lookup.validate_document("CE", "123")
        )

    def test_requires_authentication(self):
        result = lookup.lambda_handler({}, None)
        self.assertEqual(result["statusCode"], 401)

    def test_operator_rejected(self):
        result = lookup.lambda_handler(
            self.event({}, "operadores"), None
        )
        self.assertEqual(result["statusCode"], 403)

    def test_requires_authorized_lookup(self):
        result = lookup.lambda_handler(
            self.event({
                "document_type": "DNI",
                "document_number": "12345678"
            }), None
        )
        self.assertEqual(result["statusCode"], 422)

    @patch.object(lookup, "lookup_document")
    def test_successful_lookup(self, mock_lookup):
        mock_lookup.return_value = {
            "first_names": "PERSONA DE PRUEBA",
            "data_source": "FACTILIZA"
        }

        result = lookup.lambda_handler(
            self.event({
                "document_type": "DNI",
                "document_number": "12345678",
                "authorized_lookup": True
            }), None
        )

        self.assertEqual(result["statusCode"], 200)

    @patch.object(lookup, "lookup_document")
    def test_provider_unavailable(self, mock_lookup):
        mock_lookup.side_effect = RuntimeError()

        result = lookup.lambda_handler(
            self.event({
                "document_type": "DNI",
                "document_number": "12345678",
                "authorized_lookup": True
            }), None
        )

        self.assertEqual(result["statusCode"], 503)


if __name__ == "__main__":
    unittest.main()
