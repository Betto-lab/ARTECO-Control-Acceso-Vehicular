"""Validate that ARTECO environments are isolated before promotion.

The parser intentionally supports the simple ``key = value`` files used by this
repository. It has no third-party dependencies, so it can run both locally and
in GitHub Actions before Terraform obtains AWS credentials.
"""

from __future__ import annotations

import argparse
import ipaddress
import re
from pathlib import Path


ENVIRONMENTS = ("dev", "qa", "prod")
ASSIGNMENT = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")


def parse_assignments(path: Path) -> dict[str, object]:
    values: dict[str, object] = {}
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        match = ASSIGNMENT.match(line)
        if not match:
            raise ValueError(f"{path}:{line_number}: asignación no reconocida")
        key, raw_value = match.groups()
        if raw_value in {"true", "false"}:
            value: object = raw_value == "true"
        elif raw_value.startswith('"') and raw_value.endswith('"'):
            value = raw_value[1:-1]
        else:
            value = raw_value
        values[key] = value
    return values


def validate(root: Path) -> list[str]:
    errors: list[str] = []
    environment_dir = root / "environments"
    variables: dict[str, dict[str, object]] = {}
    networks: dict[str, ipaddress.IPv4Network] = {}

    for environment in ENVIRONMENTS:
        tfvars_path = environment_dir / f"{environment}.tfvars"
        backend_path = environment_dir / f"{environment}.backend.hcl"
        if not tfvars_path.is_file():
            errors.append(f"Falta {tfvars_path.relative_to(root)}")
            continue
        if not backend_path.is_file():
            errors.append(f"Falta {backend_path.relative_to(root)}")
            continue

        values = parse_assignments(tfvars_path)
        backend = parse_assignments(backend_path)
        variables[environment] = values

        if values.get("environment") != environment:
            errors.append(f"{tfvars_path.name}: environment debe ser {environment!r}")
        if values.get("project_name") != "arteco":
            errors.append(f"{tfvars_path.name}: project_name debe ser 'arteco'")
        if values.get("aws_region") != "us-east-2":
            errors.append(f"{tfvars_path.name}: aws_region debe ser 'us-east-2'")

        expected_key = f"arteco/{environment}/terraform.tfstate"
        if backend.get("key") != expected_key:
            errors.append(f"{backend_path.name}: key debe ser {expected_key!r}")

        try:
            networks[environment] = ipaddress.ip_network(str(values["vpc_cidr"]))
        except (KeyError, ValueError):
            errors.append(f"{tfvars_path.name}: vpc_cidr debe ser una red IPv4 válida")

    for index, first in enumerate(ENVIRONMENTS):
        for second in ENVIRONMENTS[index + 1 :]:
            if first in networks and second in networks and networks[first].overlaps(networks[second]):
                errors.append(f"Los CIDR de {first} y {second} no pueden superponerse")

    if variables.get("dev", {}).get("enable_cost_budget") is not True:
        errors.append("DEV debe conservar el presupuesto de costos habilitado")

    prod = variables.get("prod", {})
    for key in ("enable_database", "enable_lambda_vpc", "enable_sqs_vpc_endpoint"):
        if prod.get(key) is not True:
            errors.append(f"PROD requiere {key}=true")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    errors = validate(args.root.resolve())
    if errors:
        print("Validación de ambientes fallida:")
        for error in errors:
            print(f"- {error}")
        return 1
    print("DEV, QA y PROD están aislados y listos para promoción controlada.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
