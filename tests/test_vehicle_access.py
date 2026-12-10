import importlib.util
import os
import unittest
from unittest.mock import patch
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "lambda" / "vehicle_access" / "index.py"
SPEC = importlib.util.spec_from_file_location("vehicle_access", MODULE_PATH)
VEHICLE_ACCESS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VEHICLE_ACCESS)


def authenticated_event(body, groups=None):
    return {
        "body": body,
        "requestContext": {
            "http": {"method": "POST"},
            "authorizer": {
                "jwt": {
                    "claims": {
                        "sub": "test-user",
                        "token_use": "access",
                        "cognito:groups": (
                            ["administradores"]
                            if groups is None else groups
                        )
                    }
                }
            }
        }
    }


def register_test_vehicle(payload, client=None):
    return VEHICLE_ACCESS.register_vehicle(
        payload, client, actor_sub="test-admin"
    )


def set_test_vehicle_active(payload, active, client=None):
    return VEHICLE_ACCESS.set_vehicle_active(
        payload, active, client, actor_sub="test-admin"
    )


class FakeRdsData:
    def __init__(self, authorized=False, duplicate=False,
                 vehicle_exists=True, active=True, last_event=None):
        self.authorized = authorized
        self.duplicate = duplicate
        self.vehicle_exists = vehicle_exists
        self.active = active
        self.last_event = last_event
        self.transactions = []
        self.statements = []

    def begin_transaction(self, **request):
        self.transactions.append("BEGIN")
        return {"transactionId": "test-transaction"}

    def commit_transaction(self, **request):
        self.transactions.append("COMMIT")
        return {"transactionStatus": "committed"}

    def rollback_transaction(self, **request):
        self.transactions.append("ROLLBACK")
        return {"transactionStatus": "rolled back"}

    def execute_statement(self, **request):
        self.statements.append(request)

        if "FROM vehicle_drivers vd" in request["sql"]:
            params = {
                p["name"]: p["value"]
                for p in request["parameters"]
            }

            if (
                params.get("driver") != {"longValue": 42}
                or params.get("vehicle") != {"longValue": 7}
            ):
                return {"columnMetadata": [], "records": []}

            return {
                "columnMetadata": [
                    {"name": "id"},
                    {"name": "driver_active"},
                    {"name": "link_active"}
                ],
                "records": [[
                    {"longValue": 42},
                    {"booleanValue": True},
                    {"booleanValue": True}
                ]]
            }

        if request["sql"].startswith("SELECT version FROM schema_migrations"):
            return {
                "columnMetadata": [{"name": "version"}],
                "records": [
                    [{"stringValue": "001_schema.sql"}],
                    [{"stringValue": "002_audit_idempotency.sql"}],
                    [{"stringValue": "003_drivers.sql"}]
                ]
            }
        if request["sql"].startswith("UPDATE vehicles"):
            return {
                "numberOfRecordsUpdated": 1 if self.vehicle_exists else 0
            }
        if request["sql"].startswith("INSERT INTO vehicles"):
            if self.duplicate:
                return {"columnMetadata": [], "records": []}

            return {
                "numberOfRecordsUpdated": 1,
                "columnMetadata": [{"name": "id"}],
                "records": [[{"longValue": 7}]]
            }

        if request["sql"].startswith("SELECT id, active"):
            if not self.vehicle_exists:
                return {"columnMetadata": [], "records": []}

            return {
                "columnMetadata": [
                    {"name": "id"},
                    {"name": "active"}
                ],
                "records": [[
                    {"longValue": 7},
                    {"booleanValue": self.active}
                ]]
            }

        if request["sql"].startswith("INSERT INTO vehicle_audit"):
            return {"numberOfRecordsUpdated": 1}
        if request["sql"].startswith("SELECT event_type FROM access_events"):
            if self.last_event is None:
                return {"columnMetadata": [], "records": []}

            return {
                "columnMetadata": [{"name": "event_type"}],
                "records": [[{"stringValue": self.last_event}]]
            }

        if request["sql"].startswith("INSERT INTO access_events"):
            return {
                "columnMetadata": [{"name": "occurred_at"}],
                "records": [[{"stringValue": "2026-12-09T12:00:00+00:00"}]]
            }

        if request["sql"].startswith("SELECT id, owner_name"):
            if not self.authorized:
                return {"columnMetadata": [], "records": []}
            return {
                "columnMetadata": [
                    {"name": "id"},
                    {"name": "owner_name"},
                    {"name": "active"}
                ],
                "records": [[
                    {"longValue": 7},
                    {"stringValue": "Marielsys"},
                    {"booleanValue": self.active}
                ]],
            }
        return {"columnMetadata": [], "records": []}


class VehicleAccessTests(unittest.TestCase):
    def setUp(self):
        os.environ["DB_CLUSTER_ARN"] = "cluster"
        os.environ["DB_SECRET_ARN"] = "secret"
        VEHICLE_ACCESS._schema_ready = False

    def test_registers_vehicle(self):
        result = register_test_vehicle(
            {"plate": "ABC-123", "owner_name": "Marielsys"}, FakeRdsData()
        )
        self.assertEqual(result["plate"], "ABC123")
        self.assertTrue(result["active"])

    def test_rejects_invalid_owner_without_database_calls(self):
        for owner in (None, 123, True, [], {}, "", "   ", "a" * 121):
            with self.subTest(owner=owner):
                db = FakeRdsData()
                with self.assertRaisesRegex(ValueError, "owner_name"):
                    register_test_vehicle(
                        {"plate": "ABC123", "owner_name": owner}, db
                    )
                self.assertEqual(db.statements, [])

    def test_rejects_missing_owner(self):
        db = FakeRdsData()
        with self.assertRaisesRegex(ValueError, "owner_name"):
            register_test_vehicle({"plate": "ABC123"}, db)
        self.assertEqual(db.statements, [])

    def test_history_filters_by_normalized_plate(self):
        db = FakeRdsData()
        VEHICLE_ACCESS.list_events(db, "abc-123")
        query = db.statements[-1]
        self.assertIn("WHERE plate = :plate", query["sql"])
        self.assertEqual(query["parameters"], [{"name": "plate", "value": {"stringValue": "ABC123"}}])

    def test_history_rejects_invalid_plate_before_database_call(self):
        db = FakeRdsData()
        with self.assertRaisesRegex(ValueError, "plate"):
            VEHICLE_ACCESS.list_events(db, "abc%' OR 1=1")
        self.assertEqual(db.statements, [])

    def test_owner_boundaries_and_trimming_are_persisted(self):
        for owner in ("A", "a" * 120, "María José"):
            with self.subTest(owner=owner):
                db = FakeRdsData()
                result = register_test_vehicle(
                    {"plate": "ABC123", "owner_name": "  " + owner + "  "}, db
                )
                self.assertEqual(result["owner_name"], owner)
                parameters = next(
                    item["parameters"] for item in db.statements
                    if item["sql"].startswith("INSERT INTO vehicles")
                )
                saved = next(p for p in parameters if p["name"] == "owner")
                self.assertEqual(saved["value"]["stringValue"], owner)

    def test_persists_and_allows_registered_vehicle(self):
        result = VEHICLE_ACCESS.record_access(
            {"plate": "ABC-123", "event_type": "entry", "gate_id": "gate-01", "driver_id": 42, "identity_checked": True},
            FakeRdsData(authorized=True),
        )
        self.assertEqual(result["decision"], "ALLOW")
        self.assertTrue(result["persistence_completed"])
        self.assertEqual(result["owner_name"], "Marielsys")

    def test_persists_and_denies_unknown_vehicle(self):
        result = VEHICLE_ACCESS.record_access(
            {"plate": "ZZZ-999", "event_type": "entry", "gate_id": "gate-01"},
            FakeRdsData(authorized=False),
        )
        self.assertEqual(result["decision"], "DENY")
        self.assertTrue(result["persistence_completed"])

    def test_rejects_invalid_payload(self):
        with self.assertRaisesRegex(ValueError, "event_type"):
            VEHICLE_ACCESS.record_access(
                {"plate": "?", "event_type": "visit", "gate_id": ""}, FakeRdsData()
            )


    def test_rejects_duplicate_vehicle(self):
        db = FakeRdsData(duplicate=True)
        with self.assertRaises(VEHICLE_ACCESS.DuplicateVehicleError):
            register_test_vehicle(
                {"plate": "ABC123", "owner_name": "Nuevo propietario"}, db
            )
        self.assertIn("DO NOTHING", db.statements[-1]["sql"])

    def test_duplicate_vehicle_returns_409(self):
        with patch.object(
            VEHICLE_ACCESS,
            "register_vehicle",
            side_effect=VEHICLE_ACCESS.DuplicateVehicleError("Placa duplicada")
        ):
            result = VEHICLE_ACCESS.lambda_handler(
                authenticated_event(
                    '{"action":"register_vehicle","plate":"ABC123","request_id":"12345678-1234-4234-8234-123456789012"}'
                ), None
            )
        self.assertEqual(result["statusCode"], 409)

    def test_rejects_non_text_plate(self):
        for plate in (None, 123456, True, [], {}):
            with self.subTest(plate=plate):
                db = FakeRdsData()
                with self.assertRaises(ValueError):
                    register_test_vehicle(
                        {"plate": plate, "owner_name": "Propietario"}, db
                    )
                self.assertEqual(db.statements, [])

    def test_rejects_invalid_gate(self):
        for gate in (None, True, 123, [], "", "a" * 65):
            with self.subTest(gate=gate):
                db = FakeRdsData()
                with self.assertRaisesRegex(ValueError, "gate_id"):
                    VEHICLE_ACCESS.record_access({
                        "plate": "ABC123",
                        "event_type": "ENTRY",
                        "gate_id": gate
                    }, db)
                self.assertEqual(db.statements, [])

    def test_rejects_non_object_json(self):
        for body in ("null", "123", "[]", "true"):
            with self.subTest(body=body):
                result = VEHICLE_ACCESS.lambda_handler(
                    authenticated_event(body), None
                )
                self.assertEqual(result["statusCode"], 422)


    def test_rejects_unauthenticated_user(self):
        result = VEHICLE_ACCESS.lambda_handler(
            {"body": "{}"}, None
        )
        self.assertEqual(result["statusCode"], 401)

    def test_rejects_user_without_role(self):
        result = VEHICLE_ACCESS.lambda_handler(
            authenticated_event("{}", []), None
        )
        self.assertEqual(result["statusCode"], 403)

    def test_operator_cannot_register_vehicle(self):
        with patch.object(VEHICLE_ACCESS, "register_vehicle") as register:
            result = VEHICLE_ACCESS.lambda_handler(
                authenticated_event(
                    '{"action":"register_vehicle","request_id":"12345678-1234-4234-8234-123456789012"}',
                    ["operadores"]
                ), None
            )
            self.assertEqual(result["statusCode"], 403)
            register.assert_not_called()

    def test_admin_can_register_vehicle(self):
        with patch.object(
            VEHICLE_ACCESS,
            "register_vehicle",
            return_value={"plate": "ABC123"}
        ):
            result = VEHICLE_ACCESS.lambda_handler(
                authenticated_event(
                    '{"action":"register_vehicle","request_id":"12345678-1234-4234-8234-123456789012"}',
                    ["administradores"]
                ), None
            )
            self.assertEqual(result["statusCode"], 201)

    def test_operator_can_record_access(self):
        with patch.object(
            VEHICLE_ACCESS,
            "record_access",
            return_value={"decision": "ALLOW"}
        ):
            result = VEHICLE_ACCESS.lambda_handler(
                authenticated_event(
                    '{"plate":"ABC123","event_type":"ENTRY","gate_id":"gate-01","request_id":"12345678-1234-4234-8234-123456789012"}',
                    "[operadores]"
                ), None
            )
            self.assertEqual(result["statusCode"], 200)

    def test_rejects_identity_token(self):
        event = authenticated_event("{}")
        event["requestContext"]["authorizer"]["jwt"]["claims"]["token_use"] = "id"
        result = VEHICLE_ACCESS.lambda_handler(event, None)
        self.assertEqual(result["statusCode"], 401)


    def test_deactivates_vehicle(self):
        db = FakeRdsData()
        result = set_test_vehicle_active(
            {"plate": "ABC-123"}, False, db
        )
        self.assertFalse(result["active"])
        self.assertEqual(result["status"], "INACTIVE")
        self.assertTrue(any(
            item["sql"].startswith("UPDATE vehicles")
            for item in db.statements
        ))

    def test_reactivates_vehicle(self):
        result = set_test_vehicle_active(
            {"plate": "ABC123"}, True, FakeRdsData()
        )
        self.assertTrue(result["active"])
        self.assertEqual(result["status"], "ACTIVE")

    def test_vehicle_not_found(self):
        with self.assertRaises(VEHICLE_ACCESS.VehicleNotFoundError):
            set_test_vehicle_active(
                {"plate": "ABC123"},
                False,
                FakeRdsData(vehicle_exists=False)
            )

    def test_operator_cannot_change_vehicle_status(self):
        for action in ("deactivate_vehicle", "reactivate_vehicle"):
            with self.subTest(action=action):
                with patch.object(VEHICLE_ACCESS, "set_vehicle_active") as update:
                    result = VEHICLE_ACCESS.lambda_handler(
                        authenticated_event(
                            {"action": action, "plate": "ABC123"},
                            ["operadores"]
                        ), None
                    )
                    self.assertEqual(result["statusCode"], 403)
                    update.assert_not_called()

    def test_admin_can_change_vehicle_status(self):
        with patch.object(
            VEHICLE_ACCESS,
            "set_vehicle_active",
            return_value={"plate": "ABC123", "active": False}
        ) as update:
            result = VEHICLE_ACCESS.lambda_handler(
                authenticated_event({
                    "action": "deactivate_vehicle",
                    "plate": "ABC123",
                    "request_id": "12345678-1234-4234-8234-123456789012"
                }), None
            )
            self.assertEqual(result["statusCode"], 200)
            update.assert_called_once_with({
                "action": "deactivate_vehicle",
                "plate": "ABC123",
                "request_id": "12345678-1234-4234-8234-123456789012"
            }, False, actor_sub="test-user")

    def test_unknown_action_is_rejected(self):
        with patch.object(VEHICLE_ACCESS, "record_access") as record:
            result = VEHICLE_ACCESS.lambda_handler(
                authenticated_event({"action": "unknown"}),
                None
            )
            self.assertEqual(result["statusCode"], 422)
            record.assert_not_called()


    def test_rejects_consecutive_entry(self):
        db = FakeRdsData(authorized=True, last_event="ENTRY")
        result = VEHICLE_ACCESS.record_access({
            "plate": "ABC123",
            "event_type": "ENTRY",
            "gate_id": "gate-01"
        }, db)

        self.assertFalse(result["authorized"])
        self.assertEqual(result["reason"], "ALREADY_INSIDE")

    def test_allows_exit_after_entry(self):
        db = FakeRdsData(authorized=True, last_event="ENTRY")
        result = VEHICLE_ACCESS.record_access({
            "plate": "ABC123",
            "event_type": "EXIT", "driver_id": 42, "identity_checked": True,
            "gate_id": "gate-01"
        }, db)

        self.assertTrue(result["authorized"])
        self.assertEqual(result["reason"], "EXIT_ALLOWED")

    def test_rejects_exit_without_entry(self):
        db = FakeRdsData(authorized=True, last_event="EXIT")
        result = VEHICLE_ACCESS.record_access({
            "plate": "ABC123",
            "event_type": "EXIT",
            "gate_id": "gate-01"
        }, db)

        self.assertFalse(result["authorized"])
        self.assertEqual(result["reason"], "EXIT_WITHOUT_ENTRY")

    def test_inactive_vehicle_access_rules(self):
        decide = VEHICLE_ACCESS._access_decision

        self.assertEqual(
            decide(True, False, "EXIT", "ENTRY"),
            (False, "VEHICLE_INACTIVE")
        )

        self.assertEqual(
            decide(True, False, "ENTRY", "EXIT"),
            (True, "EXIT_ALLOWED")
        )

    def test_access_uses_transaction(self):
        db = FakeRdsData(authorized=True)

        VEHICLE_ACCESS.record_access({
            "plate": "ABC123",
            "event_type": "ENTRY",
            "gate_id": "gate-01"
        }, db)

        self.assertEqual(db.transactions, ["BEGIN", "COMMIT"])

        locked = next(
            statement for statement in db.statements
            if "FOR UPDATE" in statement["sql"]
        )

        self.assertEqual(
            locked["transactionId"], "test-transaction"
        )

        self.assertEqual(
            db.statements[-1]["transactionId"], "test-transaction"
        )

    def test_rolls_back_failed_transaction(self):
        db = FakeRdsData(authorized=True)
        VEHICLE_ACCESS._schema_ready = True

        with patch.object(
            db, "execute_statement",
            side_effect=RuntimeError("Simulated failure")
        ):
            with self.assertRaises(RuntimeError):
                VEHICLE_ACCESS.record_access({
                    "plate": "ABC123",
                    "event_type": "ENTRY",
                    "gate_id": "gate-01"
                }, db)

        self.assertEqual(db.transactions, ["BEGIN", "ROLLBACK"])


    def test_persists_access_actor_and_reason(self):
        db = FakeRdsData(authorized=True)

        VEHICLE_ACCESS.record_access(
            {
                "plate": "ABC123",
                "event_type": "ENTRY",
                "gate_id": "gate-01", "driver_id": 42, "identity_checked": True
            },
            db,
            actor_sub="operator-123"
        )

        statement = next(
            item for item in db.statements
            if item["sql"].startswith("INSERT INTO access_events")
        )

        params = {
            item["name"]: item["value"]
            for item in statement["parameters"]
        }

        self.assertEqual(
            params["actor_sub"],
            {"stringValue": "operator-123"}
        )

        self.assertEqual(
            params["decision_reason"],
            {"stringValue": "ENTRY_ALLOWED"}
        )

    def test_actor_identity_cannot_be_spoofed(self):
        payload = {
            "plate": "ABC123",
            "event_type": "ENTRY",
            "gate_id": "gate-01",
            "request_id": "12345678-1234-4234-8234-123456789012",
            "actor_sub": "fake-administrator"
        }

        with patch.object(
            VEHICLE_ACCESS,
            "record_access",
            return_value={"decision": "ALLOW"}
        ) as record:

            response = VEHICLE_ACCESS.lambda_handler(
                authenticated_event(payload, ["operadores"]),
                None
            )

            self.assertEqual(response["statusCode"], 200)

            record.assert_called_once_with(
                payload,
                actor_sub="test-user"
            )

    def test_denied_access_persists_reason(self):
        db = FakeRdsData(authorized=True, last_event="ENTRY")

        VEHICLE_ACCESS.record_access(
            {
                "plate": "ABC123",
                "event_type": "ENTRY",
                "gate_id": "gate-01"
            },
            db,
            actor_sub="operator-123"
        )

        statement = next(
            item for item in db.statements
            if item["sql"].startswith("INSERT INTO access_events")
        )

        params = {
            item["name"]: item["value"]
            for item in statement["parameters"]
        }

        self.assertEqual(
            params["decision_reason"],
            {"stringValue": "ALREADY_INSIDE"}
        )

        self.assertEqual(
            params["authorized"],
            {"booleanValue": False}
        )


    def test_registration_persists_admin_audit(self):
        db = FakeRdsData()

        register_test_vehicle({
            "plate": "ABC123",
            "owner_name": "Test Owner"
        }, db)

        audit = next(
            item for item in db.statements
            if item["sql"].startswith("INSERT INTO vehicle_audit")
        )

        params = {
            item["name"]: item["value"]
            for item in audit["parameters"]
        }

        self.assertEqual(
            params["actor_sub"], {"stringValue": "test-admin"}
        )
        self.assertEqual(
            params["action"], {"stringValue": "REGISTER_VEHICLE"}
        )
        self.assertEqual(
            params["previous_active"], {"isNull": True}
        )
        self.assertEqual(
            params["new_active"], {"booleanValue": True}
        )
        self.assertEqual(db.transactions, ["BEGIN", "COMMIT"])
        self.assertEqual(audit["transactionId"], "test-transaction")

    def test_status_changes_persist_admin_audit(self):
        for previous, new in (
            (True, False), (False, True), (False, False)
        ):
            with self.subTest(previous=previous, new=new):
                db = FakeRdsData(active=previous)

                set_test_vehicle_active(
                    {"plate": "ABC123"}, new, db
                )

                audit = next(
                    item for item in db.statements
                    if item["sql"].startswith("INSERT INTO vehicle_audit")
                )

                params = {
                    item["name"]: item["value"]
                    for item in audit["parameters"]
                }

                self.assertEqual(
                    params["previous_active"],
                    {"booleanValue": previous}
                )
                self.assertEqual(
                    params["new_active"],
                    {"booleanValue": new}
                )

                self.assertEqual(
                    params["actor_sub"],
                    {"stringValue": "test-admin"}
                )

                self.assertEqual(
                    db.transactions, ["BEGIN", "COMMIT"]
                )

    def test_admin_audit_failure_rolls_back_change(self):
        db = FakeRdsData()
        original = db.execute_statement

        def execute(**request):
            if request["sql"].startswith("INSERT INTO vehicle_audit"):
                raise RuntimeError("Audit failure")
            return original(**request)

        with patch.object(db, "execute_statement", side_effect=execute):
            with self.assertRaises(RuntimeError):
                set_test_vehicle_active(
                    {"plate": "ABC123"}, False, db
                )

        self.assertEqual(db.transactions, ["BEGIN", "ROLLBACK"])

    def test_admin_actor_cannot_be_spoofed(self):
        payload = {
            "action": "register_vehicle",
            "plate": "ABC123",
            "owner_name": "Test Owner",
            "request_id": "12345678-1234-4234-8234-123456789012",
            "actor_sub": "fake-admin"
        }

        with patch.object(
            VEHICLE_ACCESS,
            "register_vehicle",
            return_value={"plate": "ABC123"}
        ) as register:
            result = VEHICLE_ACCESS.lambda_handler(
                authenticated_event(payload), None
            )

            self.assertEqual(result["statusCode"], 201)
            register.assert_called_once_with(
                payload, actor_sub="test-user"
            )


class IdempotentRdsData(FakeRdsData):
    def __init__(self):
        super().__init__(authorized=True)
        self.requests = {}

    def execute_statement(self, **request):
        sql = request["sql"]

        if not (
            sql.startswith("INSERT INTO access_requests")
            or sql.startswith("SELECT payload_hash")
            or sql.startswith("UPDATE access_requests")
        ):
            return super().execute_statement(**request)

        self.statements.append(request)

        params = {
            item["name"]: item["value"]["stringValue"]
            for item in request["parameters"]
        }

        key = (params["actor_sub"], params["request_id"])

        if sql.startswith("INSERT INTO access_requests"):
            if key in self.requests:
                return {"columnMetadata": [], "records": []}

            self.requests[key] = {
                "payload_hash": params["payload_hash"],
                "response": None
            }

            return {
                "columnMetadata": [{"name": "request_id"}],
                "records": [[{"stringValue": params["request_id"]}]]
            }

        if sql.startswith("SELECT payload_hash"):
            saved = self.requests[key]

            return {
                "columnMetadata": [
                    {"name": "payload_hash"},
                    {"name": "response"}
                ],
                "records": [[
                    {"stringValue": saved["payload_hash"]},
                    {"stringValue": saved["response"]}
                ]]
            }

        self.requests[key]["response"] = params["response"]
        return {"numberOfRecordsUpdated": 1}


class AccessIdempotencyTests(unittest.TestCase):
    def setUp(self):
        os.environ["DB_CLUSTER_ARN"] = "cluster"
        os.environ["DB_SECRET_ARN"] = "secret"
        VEHICLE_ACCESS._schema_ready = False

        self.payload = {
            "plate": "ABC123",
            "event_type": "ENTRY",
            "gate_id": "gate-01",
            "request_id": "12345678-1234-4234-8234-123456789012"
        }

    def test_repeated_request_returns_original_result(self):
        db = IdempotentRdsData()

        first = VEHICLE_ACCESS.record_access(
            self.payload, db, actor_sub="operator-1"
        )

        second = VEHICLE_ACCESS.record_access(
            self.payload, db, actor_sub="operator-1"
        )

        self.assertEqual(first, second)

        events = [
            item for item in db.statements
            if item["sql"].startswith("INSERT INTO access_events")
        ]

        self.assertEqual(len(events), 1)

    def test_same_request_id_with_different_payload_is_rejected(self):
        db = IdempotentRdsData()

        VEHICLE_ACCESS.record_access(
            self.payload, db, actor_sub="operator-1"
        )

        changed = {
            **self.payload,
            "event_type": "EXIT"
        }

        with self.assertRaises(
            VEHICLE_ACCESS.IdempotencyConflictError
        ):
            VEHICLE_ACCESS.record_access(
                changed, db, actor_sub="operator-1"
            )

        self.assertEqual(db.transactions[-1], "ROLLBACK")

    def test_request_ids_are_isolated_by_actor(self):
        db = IdempotentRdsData()

        first = VEHICLE_ACCESS.record_access(
            self.payload, db, actor_sub="operator-1"
        )

        second = VEHICLE_ACCESS.record_access(
            self.payload, db, actor_sub="operator-2"
        )

        self.assertNotEqual(
            first["event_id"], second["event_id"]
        )

        self.assertEqual(len(db.requests), 2)

    def test_invalid_request_id_is_rejected(self):
        db = IdempotentRdsData()

        invalid = {
            **self.payload,
            "request_id": "invalid-id"
        }

        with self.assertRaises(ValueError):
            VEHICLE_ACCESS.record_access(
                invalid, db, actor_sub="operator-1"
            )

        self.assertEqual(db.statements, [])

    def test_idempotency_conflict_returns_409(self):
        with patch.object(
            VEHICLE_ACCESS,
            "record_access",
            side_effect=VEHICLE_ACCESS.IdempotencyConflictError(
                "Request conflict"
            )
        ):
            result = VEHICLE_ACCESS.lambda_handler(
                authenticated_event(self.payload),
                None
            )

        self.assertEqual(result["statusCode"], 409)


    def test_api_requires_request_id(self):
        for missing in (None, "", 123):
            with self.subTest(request_id=missing):
                payload = {
                    "plate": "ABC123",
                    "event_type": "ENTRY",
                    "gate_id": "gate-01",
                    "request_id": missing
                }

                with patch.object(
                    VEHICLE_ACCESS, "record_access"
                ) as record:
                    response = VEHICLE_ACCESS.lambda_handler(
                        authenticated_event(payload),
                        None
                    )

                    self.assertEqual(response["statusCode"], 422)
                    record.assert_not_called()


class AdminIdempotencyTests(unittest.TestCase):
    def setUp(self):
        os.environ["DB_CLUSTER_ARN"] = "cluster"
        os.environ["DB_SECRET_ARN"] = "secret"
        VEHICLE_ACCESS._schema_ready = False

        self.payload = {
            "plate": "ABC123",
            "owner_name": "Test Owner",
            "request_id": "12345678-1234-4234-8234-123456789012"
        }

    def test_admin_registration_is_idempotent(self):
        db = IdempotentRdsData()

        first = VEHICLE_ACCESS.register_vehicle(
            self.payload, db, actor_sub="admin-1"
        )

        second = VEHICLE_ACCESS.register_vehicle(
            self.payload, db, actor_sub="admin-1"
        )

        self.assertEqual(first, second)

        for prefix in (
            "INSERT INTO vehicles",
            "INSERT INTO vehicle_audit"
        ):
            self.assertEqual(
                sum(
                    item["sql"].startswith(prefix)
                    for item in db.statements
                ),
                1
            )

    def test_admin_status_change_is_idempotent(self):
        db = IdempotentRdsData()

        first = VEHICLE_ACCESS.set_vehicle_active(
            self.payload, False, db, actor_sub="admin-1"
        )

        second = VEHICLE_ACCESS.set_vehicle_active(
            self.payload, False, db, actor_sub="admin-1"
        )

        self.assertEqual(first, second)

        for prefix in (
            "UPDATE vehicles",
            "INSERT INTO vehicle_audit"
        ):
            self.assertEqual(
                sum(
                    item["sql"].startswith(prefix)
                    for item in db.statements
                ),
                1
            )

    def test_admin_request_conflict(self):
        db = IdempotentRdsData()

        VEHICLE_ACCESS.register_vehicle(
            self.payload, db, actor_sub="admin-1"
        )

        with self.assertRaises(
            VEHICLE_ACCESS.IdempotencyConflictError
        ):
            VEHICLE_ACCESS.set_vehicle_active(
                self.payload, False, db, actor_sub="admin-1"
            )

        self.assertEqual(db.transactions[-1], "ROLLBACK")

    def test_admin_idempotency_storage_failure_rolls_back(self):
        db = IdempotentRdsData()
        original = db.execute_statement

        def execute(**request):
            if request["sql"].startswith("UPDATE access_requests"):
                raise RuntimeError("Storage failure")
            return original(**request)

        with patch.object(
            db, "execute_statement", side_effect=execute
        ):
            with self.assertRaises(RuntimeError):
                VEHICLE_ACCESS.register_vehicle(
                    self.payload, db, actor_sub="admin-1"
                )

        self.assertEqual(db.transactions, ["BEGIN", "ROLLBACK"])


    def test_admin_api_requires_valid_request_id(self):
        for action in (
            "register_vehicle",
            "deactivate_vehicle",
            "reactivate_vehicle"
        ):
            for invalid in (None, "", 123, "invalid-uuid"):
                with self.subTest(action=action, request_id=invalid):
                    payload = {
                        "action": action,
                        "plate": "ABC123",
                        "owner_name": "Test Owner",
                        "request_id": invalid
                    }

                    with patch.object(
                        VEHICLE_ACCESS, "register_vehicle"
                    ) as register, patch.object(
                        VEHICLE_ACCESS, "set_vehicle_active"
                    ) as update:
                        response = VEHICLE_ACCESS.lambda_handler(
                            authenticated_event(payload),
                            None
                        )

                        self.assertEqual(response["statusCode"], 422)
                        register.assert_not_called()
                        update.assert_not_called()

    def test_access_api_rejects_invalid_uuid(self):
        with patch.object(
            VEHICLE_ACCESS, "record_access"
        ) as record:
            response = VEHICLE_ACCESS.lambda_handler(
                authenticated_event({
                    "action": "record_access",
                    "plate": "ABC123",
                    "event_type": "ENTRY",
                    "gate_id": "gate-01",
                    "request_id": "invalid-uuid"
                }),
                None
            )

            self.assertEqual(response["statusCode"], 422)
            record.assert_not_called()


class SchemaReadinessTests(unittest.TestCase):
    def setUp(self):
        os.environ["DB_CLUSTER_ARN"] = "cluster"
        os.environ["DB_SECRET_ARN"] = "secret"
        VEHICLE_ACCESS._schema_ready = False

    def test_runtime_does_not_create_tables(self):
        db = FakeRdsData()

        register_test_vehicle({
            "plate": "ABC123",
            "owner_name": "Test Owner"
        }, db)

        self.assertTrue(
            VEHICLE_ACCESS._schema_ready
        )

        self.assertFalse(any(
            item["sql"].lstrip().upper().startswith(
                ("CREATE ", "ALTER ", "DROP ")
            )
            for item in db.statements
        ))

    def test_runtime_rejects_missing_migrations(self):
        db = FakeRdsData()

        with patch.object(
            db, "execute_statement",
            return_value={
                "columnMetadata": [],
                "records": []
            }
        ):
            with self.assertRaises(RuntimeError):
                register_test_vehicle({
                    "plate": "ABC123",
                    "owner_name": "Test Owner"
                }, db)

        self.assertFalse(
            VEHICLE_ACCESS._schema_ready
        )

        self.assertEqual(db.transactions, [])


if __name__ == "__main__":
    unittest.main()
