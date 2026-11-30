import json
import unittest
from pathlib import Path


IAM_DIR = Path(__file__).parents[1] / "docs" / "iam"


class IamTemplateTests(unittest.TestCase):
    def test_all_iam_documents_are_valid_json(self):
        for policy_path in IAM_DIR.glob("*.json"):
            with self.subTest(policy=policy_path.name):
                document = json.loads(policy_path.read_text(encoding="utf-8"))
                self.assertEqual(document["Version"], "2012-10-17")
                self.assertTrue(document["Statement"])

    def test_oidc_trust_is_bound_to_its_environment(self):
        for environment in ("qa", "prod"):
            path = IAM_DIR / f"ARTECO-OIDC-Trust-{environment.upper()}.json"
            document = json.loads(path.read_text(encoding="utf-8"))
            condition = document["Statement"][0]["Condition"]["StringEquals"]
            self.assertEqual(condition["token.actions.githubusercontent.com:aud"], "sts.amazonaws.com")
            self.assertTrue(condition["token.actions.githubusercontent.com:sub"].endswith(f":environment:{environment}"))

    def test_state_policies_cannot_cross_environment_prefixes(self):
        for environment in ("qa", "prod"):
            path = IAM_DIR / f"ARTECO-TerraformState-{environment.upper()}.json"
            document = json.loads(path.read_text(encoding="utf-8"))
            rendered = json.dumps(document)
            expected_prefix = f"arteco/{environment}/"
            other_prefix = "arteco/prod/" if environment == "qa" else "arteco/qa/"
            self.assertIn(expected_prefix, rendered)
            self.assertNotIn(other_prefix, rendered)


if __name__ == "__main__":
    unittest.main()
