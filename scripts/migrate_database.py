import argparse
import hashlib
import re
from pathlib import Path


DATABASE_DIR = Path(__file__).resolve().parents[1] / "database"


def load_migrations():
    migrations = []

    for path in sorted(DATABASE_DIR.glob("*.sql")):
        content = path.read_text(encoding="utf-8-sig")

        checksum = hashlib.sha256(
            content.encode("utf-8")
        ).hexdigest()

        sql = re.sub(r"(?m)^\s*--.*$", "", content)

        statements = [
            statement.strip()
            for statement in sql.split(";")
            if statement.strip()
        ]

        migrations.append((path.name, checksum, statements))

    return migrations


def apply_migrations(client, connection, migrations):
    transaction_id = client.begin_transaction(
        **connection
    )["transactionId"]

    transaction = {
        "resourceArn": connection["resourceArn"],
        "secretArn": connection["secretArn"],
        "transactionId": transaction_id
    }

    def execute(sql, parameters=None):
        return client.execute_statement(
            **connection,
            transactionId=transaction_id,
            sql=sql,
            parameters=parameters or [],
            continueAfterTimeout=sql.lstrip().upper().startswith(
                ("CREATE ", "ALTER ")
            )
        )

    try:
        execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
        execute("SET LOCAL lock_timeout = '5s'")
        execute("SET LOCAL statement_timeout = '25s'")

        execute(
            "SELECT 1 FROM pg_advisory_xact_lock(748291)"
        )

        execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                checksum CHAR(64) NOT NULL,
                applied_at TIMESTAMPTZ NOT NULL
                    DEFAULT CURRENT_TIMESTAMP
            )
        """)

        for name, checksum, statements in migrations:
            name_param = {
                "name": "version",
                "value": {"stringValue": name}
            }

            result = execute(
                "SELECT checksum FROM schema_migrations "
                "WHERE version = :version",
                [name_param]
            )

            records = result.get("records", [])

            if records:
                previous = records[0][0]["stringValue"]

                if previous != checksum:
                    raise RuntimeError(
                        "Migration modified: " + name
                    )

                print("SKIPPED:", name)
                continue

            for statement in statements:
                execute(statement)

            execute(
                "INSERT INTO schema_migrations "
                "(version, checksum) "
                "VALUES (:version, :checksum)",
                [
                    name_param,
                    {
                        "name": "checksum",
                        "value": {"stringValue": checksum}
                    }
                ]
            )

            print("PREPARED:", name)

        client.commit_transaction(**transaction)
        print("All migrations committed successfully.")

    except Exception:
        try:
            client.rollback_transaction(**transaction)
        except Exception:
            print("Could not confirm rollback.")

        raise


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--region")
    parser.add_argument("--cluster-arn")
    parser.add_argument("--secret-arn")
    parser.add_argument("--database")

    args = parser.parse_args()
    migrations = load_migrations()

    if not migrations:
        parser.error("No migrations found.")

    for name, checksum, statements in migrations:
        print(
            f"{name}: {len(statements)} statements"
        )

    if not args.apply:
        print("DRY RUN: no AWS resources modified.")
        return

    if not all([
        args.region,
        args.cluster_arn,
        args.secret_arn,
        args.database
    ]):
        parser.error("Missing database connection parameters.")

    import boto3

    client = boto3.client(
        "rds-data",
        region_name=args.region
    )

    connection = {
        "resourceArn": args.cluster_arn,
        "secretArn": args.secret_arn,
        "database": args.database
    }

    apply_migrations(
        client,
        connection,
        migrations
    )


if __name__ == "__main__":
    main()
