import tempfile
import unittest
from pathlib import Path

from scripts.validate_environment_promotion import ENVIRONMENTS, validate


ROOT = Path(__file__).resolve().parents[1]


class EnvironmentPromotionTests(unittest.TestCase):
    def test_repository_environments_are_isolated(self):
        self.assertEqual([], validate(ROOT))

    def test_every_environment_has_tfvars_and_backend(self):
        for environment in ENVIRONMENTS:
            with self.subTest(environment=environment):
                self.assertTrue((ROOT / "environments" / f"{environment}.tfvars").is_file())
                self.assertTrue((ROOT / "environments" / f"{environment}.backend.hcl").is_file())

    def test_shared_state_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory)
            (fixture / "environments").mkdir()
            for environment in ENVIRONMENTS:
                (fixture / "environments" / f"{environment}.tfvars").write_text(
                    "\n".join(
                        [
                            'project_name = "arteco"',
                            f'environment = "{environment}"',
                            'aws_region = "us-east-2"',
                            f'vpc_cidr = "10.{10 + ENVIRONMENTS.index(environment) * 10}.0.0/16"',
                            f"enable_cost_budget = {'true' if environment == 'dev' else 'false'}",
                            f"enable_database = {'true' if environment == 'prod' else 'false'}",
                            f"enable_lambda_vpc = {'true' if environment == 'prod' else 'false'}",
                            f"enable_sqs_vpc_endpoint = {'true' if environment == 'prod' else 'false'}",
                        ]
                    ),
                    encoding="utf-8",
                )
                (fixture / "environments" / f"{environment}.backend.hcl").write_text(
                    'key = "arteco/dev/terraform.tfstate"\n', encoding="utf-8"
                )

            errors = validate(fixture)
            self.assertTrue(any("qa.backend.hcl" in error for error in errors))
            self.assertTrue(any("prod.backend.hcl" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
