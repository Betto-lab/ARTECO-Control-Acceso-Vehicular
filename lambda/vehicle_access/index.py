"""Registro y consulta persistente de accesos vehiculares en Aurora."""

import uuid
import hashlib
import json
import os
import re

PLATE_PATTERN = re.compile(r"^[A-Z0-9]{5,8}$")
ALLOWED_EVENT_TYPES = {"ENTRY", "EXIT"}
_schema_ready = False


class DuplicateVehicleError(Exception):
    pass


class IdempotencyConflictError(Exception):
    pass


class VehicleNotFoundError(Exception):
    pass


def _response(status_code, payload):
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps(payload, default=str),
    }


def _parse_body(event):
    body = event.get("body", event)
    if isinstance(body, str):
        body = json.loads(body)
    if isinstance(body, dict):
        return body
    raise ValueError("El cuerpo debe ser un objeto JSON")


def _database(client=None):
    cluster_arn = os.getenv("DB_CLUSTER_ARN", "")
    secret_arn = os.getenv("DB_SECRET_ARN", "")
    if not cluster_arn or not secret_arn:
        raise RuntimeError("La base de datos no esta configurada")
    if client is None:
        import boto3
        client = boto3.client("rds-data")
    return client, {
        "resourceArn": cluster_arn,
        "secretArn": secret_arn,
        "database": os.getenv("DB_NAME", "arteco"),
    }


def _execute(client, connection, sql, parameters=None):
    return client.execute_statement(
        **connection,
        sql=sql,
        parameters=parameters or [],
        includeResultMetadata=True,
    )


def _ensure_schema(client, connection):
    global _schema_ready

    if _schema_ready:
        return

    required = {
        "001_schema.sql",
        "002_audit_idempotency.sql"
    }

    result = _execute(
        client,
        connection,
        """SELECT version FROM schema_migrations
           WHERE version IN (
               '001_schema.sql',
               '002_audit_idempotency.sql'
           )"""
    )

    applied = {
        row["version"]
        for row in _records(result)
    }

    if not required.issubset(applied):
        raise RuntimeError(
            "La base de datos requiere migraciones"
        )

    _schema_ready = True


def _value(field):
    if not field:
        return None
    return next(iter(field.values()))


def _records(result):
    columns = [item["name"] for item in result.get("columnMetadata", [])]
    return [dict(zip(columns, (_value(field) for field in row))) for row in result.get("records", [])]


def _admin_transaction(
    db, connection, operation, *,
    actor_sub, request_id, request_payload
):
    request_params = None

    if request_id is not None:
        if not isinstance(request_id, str):
            raise ValueError("request_id debe ser un UUID")

        try:
            request_id = str(uuid.UUID(request_id))
        except ValueError:
            raise ValueError("request_id debe ser un UUID valido")

        canonical = json.dumps(
            request_payload,
            sort_keys=True,
            separators=(",", ":")
        )

        payload_hash = hashlib.sha256(
            canonical.encode("utf-8")
        ).hexdigest()

        request_params = [
            {"name": "actor_sub", "value": {"stringValue": actor_sub}},
            {"name": "request_id", "value": {"stringValue": request_id}}
        ]

    transaction_id = db.begin_transaction(
        **connection
    )["transactionId"]

    transaction = {
        "resourceArn": connection["resourceArn"],
        "secretArn": connection["secretArn"],
        "transactionId": transaction_id
    }

    tx_connection = {
        **connection,
        "transactionId": transaction_id
    }

    try:
        _execute(
            db, tx_connection,
            "SET TRANSACTION ISOLATION LEVEL READ COMMITTED"
        )

        if request_params is not None:
            reserved = _execute(
                db, tx_connection,
                """INSERT INTO access_requests
                   (actor_sub, request_id, payload_hash)
                   VALUES (
                       :actor_sub,
                       CAST(:request_id AS UUID),
                       :payload_hash
                   )
                   ON CONFLICT (actor_sub, request_id) DO NOTHING
                   RETURNING request_id::text AS request_id""",
                request_params + [
                    {
                        "name": "payload_hash",
                        "value": {"stringValue": payload_hash}
                    }
                ]
            )

            if not _records(reserved):
                previous = _records(_execute(
                    db, tx_connection,
                    """SELECT payload_hash, response::text AS response
                       FROM access_requests
                       WHERE actor_sub = :actor_sub
                       AND request_id = CAST(:request_id AS UUID)""",
                    request_params
                ))

                if len(previous) != 1:
                    raise RuntimeError("Solicitud previa no encontrada")

                if previous[0]["payload_hash"] != payload_hash:
                    raise IdempotencyConflictError(
                        "El identificador ya fue usado con otros datos"
                    )

                cached = previous[0]["response"]

                if not isinstance(cached, str):
                    raise RuntimeError("Respuesta previa no disponible")

                result = json.loads(cached)

                if not isinstance(result, dict):
                    raise RuntimeError("Respuesta previa invalida")

                db.commit_transaction(**transaction)
                return result

        result = operation(tx_connection)

        if request_params is not None:
            stored = _execute(
                db, tx_connection,
                """UPDATE access_requests
                   SET response = CAST(:response AS JSONB)
                   WHERE actor_sub = :actor_sub
                   AND request_id = CAST(:request_id AS UUID)""",
                request_params + [
                    {
                        "name": "response",
                        "value": {
                            "stringValue": json.dumps(result)
                        }
                    }
                ]
            )

            if stored.get("numberOfRecordsUpdated") != 1:
                raise RuntimeError("No se pudo conservar la respuesta")

        db.commit_transaction(**transaction)
        return result

    except Exception:
        try:
            db.rollback_transaction(**transaction)
        except Exception:
            print("admin_transaction_rollback_failed")
        raise


def _write_vehicle_audit(
    db, connection, vehicle_id, plate, actor_sub,
    action, previous_active, new_active
):
    result = _execute(
        db, connection,
        """INSERT INTO vehicle_audit (
            vehicle_id, plate, actor_sub, action,
            previous_active, new_active
        ) VALUES (
            :vehicle_id, :plate, :actor_sub, :action,
            :previous_active, :new_active
        )""",
        [
            {"name": "vehicle_id", "value": {"longValue": vehicle_id}},
            {"name": "plate", "value": {"stringValue": plate}},
            {"name": "actor_sub", "value": {"stringValue": actor_sub}},
            {"name": "action", "value": {"stringValue": action}},
            {
                "name": "previous_active",
                "value": (
                    {"isNull": True}
                    if previous_active is None
                    else {"booleanValue": previous_active}
                )
            },
            {"name": "new_active", "value": {"booleanValue": new_active}}
        ]
    )

    if result.get("numberOfRecordsUpdated") != 1:
        raise RuntimeError("No se pudo confirmar la auditoria")


def register_vehicle(payload, client=None, *, actor_sub):
    raw_plate = payload.get("plate")
    plate = raw_plate.upper().replace("-", "").strip() if isinstance(raw_plate, str) else ""
    owner_name = payload.get("owner_name")
    if not isinstance(owner_name, str):
        raise ValueError("owner_name debe ser texto")
    owner_name = owner_name.strip()
    if not 1 <= len(owner_name) <= 120:
        raise ValueError("owner_name debe contener entre 1 y 120 caracteres")
    if not PLATE_PATTERN.fullmatch(plate):
        raise ValueError("plate debe contener entre 5 y 8 caracteres alfanumericos")
    if not isinstance(actor_sub, str) or not actor_sub.strip():
        raise ValueError("Identidad administrativa requerida")

    db, connection = _database(client)
    _ensure_schema(db, connection)

    def operation(tx):
        inserted = _execute(
            db, tx,
            """INSERT INTO vehicles (plate, owner_name, active)
               VALUES (:plate, :owner, TRUE)
               ON CONFLICT (plate) DO NOTHING
               RETURNING id""",
            [
                {"name": "plate", "value": {"stringValue": plate}},
                {"name": "owner", "value": {"stringValue": owner_name}}
            ]
        )

        rows = _records(inserted)

        if not rows:
            raise DuplicateVehicleError(
                "La placa ya se encuentra registrada"
            )

        if len(rows) != 1:
            raise RuntimeError("No se pudo confirmar el registro")

        _write_vehicle_audit(
            db, tx, rows[0]["id"], plate, actor_sub,
            "REGISTER_VEHICLE", None, True
        )

        return {
            "plate": plate,
            "owner_name": owner_name,
            "active": True
        }

    return _admin_transaction(
        db, connection, operation,
        actor_sub=actor_sub,
        request_id=payload.get("request_id"),
        request_payload={
            "action": "register_vehicle",
            "plate": plate,
            "owner_name": owner_name
        }
    )


def set_vehicle_active(payload, active, client=None, *, actor_sub):
    raw_plate = payload.get("plate")

    plate = (
        raw_plate.upper().replace("-", "").strip()
        if isinstance(raw_plate, str) else ""
    )

    if not PLATE_PATTERN.fullmatch(plate):
        raise ValueError("plate debe contener entre 5 y 8 caracteres alfanumericos")

    if not isinstance(actor_sub, str) or not actor_sub.strip():
        raise ValueError("Identidad administrativa requerida")

    if not isinstance(active, bool):
        raise ValueError("Estado vehicular invalido")

    db, connection = _database(client)
    _ensure_schema(db, connection)

    def operation(tx):
        existing = _execute(
            db, tx,
            """SELECT id, active FROM vehicles
               WHERE plate = :plate
               FOR UPDATE""",
            [
                {"name": "plate", "value": {"stringValue": plate}}
            ]
        )

        rows = _records(existing)

        if not rows:
            raise VehicleNotFoundError("El vehiculo no existe")

        previous_active = rows[0]["active"]

        updated = _execute(
            db, tx,
            """UPDATE vehicles
               SET active = :active
               WHERE plate = :plate""",
            [
                {"name": "plate", "value": {"stringValue": plate}},
                {"name": "active", "value": {"booleanValue": active}}
            ]
        )

        if updated.get("numberOfRecordsUpdated") != 1:
            raise RuntimeError("No se pudo confirmar la actualizacion")

        _write_vehicle_audit(
            db, tx, rows[0]["id"], plate, actor_sub,
            "REACTIVATE_VEHICLE" if active else "DEACTIVATE_VEHICLE",
            previous_active, active
        )

        return {
            "plate": plate,
            "active": active,
            "status": "ACTIVE" if active else "INACTIVE"
        }

    return _admin_transaction(
        db, connection, operation,
        actor_sub=actor_sub,
        request_id=payload.get("request_id"),
        request_payload={
            "action": "reactivate_vehicle" if active else "deactivate_vehicle",
            "plate": plate
        }
    )


def record_access(payload, client=None, *, actor_sub=None):
    raw_plate = payload.get("plate")
    raw_event = payload.get("event_type")
    raw_gate = payload.get("gate_id")

    plate = raw_plate.upper().replace("-", "").strip() if isinstance(raw_plate, str) else ""
    event_type = raw_event.upper().strip() if isinstance(raw_event, str) else ""
    gate_id = raw_gate.strip() if isinstance(raw_gate, str) else ""
    errors = []
    if not PLATE_PATTERN.fullmatch(plate):
        errors.append("plate debe contener entre 5 y 8 caracteres alfanumericos")
    if event_type not in ALLOWED_EVENT_TYPES:
        errors.append("event_type debe ser ENTRY o EXIT")
    if not 1 <= len(gate_id) <= 64:
        errors.append("gate_id debe contener entre 1 y 64 caracteres")
    if errors:
        raise ValueError("; ".join(errors))

    request_id = payload.get("request_id")
    request_params = None

    if request_id is not None:
        if not isinstance(request_id, str):
            raise ValueError("request_id debe ser un UUID")

        try:
            request_id = str(uuid.UUID(request_id))
        except ValueError:
            raise ValueError("request_id debe ser un UUID valido")

        if not isinstance(actor_sub, str) or not actor_sub.strip():
            raise ValueError("Identidad requerida para la solicitud")

        canonical_payload = json.dumps(
            {
                "plate": plate,
                "event_type": event_type,
                "gate_id": gate_id
            },
            sort_keys=True,
            separators=(",", ":")
        )

        payload_hash = hashlib.sha256(
            canonical_payload.encode("utf-8")
        ).hexdigest()

        request_params = [
            {"name": "actor_sub", "value": {"stringValue": actor_sub}},
            {"name": "request_id", "value": {"stringValue": request_id}}
        ]

    db, connection = _database(client)
    _ensure_schema(db, connection)

    transaction_id = db.begin_transaction(
        **connection
    )["transactionId"]

    transaction = {
        "resourceArn": connection["resourceArn"],
        "secretArn": connection["secretArn"],
        "transactionId": transaction_id
    }

    tx_connection = {
        **connection,
        "transactionId": transaction_id
    }

    try:
        _execute(
            db, tx_connection,
            "SET TRANSACTION ISOLATION LEVEL READ COMMITTED"
        )

        if request_params is not None:
            reserved = _execute(
                db, tx_connection,
                """INSERT INTO access_requests
                   (actor_sub, request_id, payload_hash)
                   VALUES (
                       :actor_sub,
                       CAST(:request_id AS UUID),
                       :payload_hash
                   )
                   ON CONFLICT (actor_sub, request_id) DO NOTHING
                   RETURNING request_id::text AS request_id""",
                request_params + [
                    {
                        "name": "payload_hash",
                        "value": {"stringValue": payload_hash}
                    }
                ]
            )

            if not _records(reserved):
                previous_request = _execute(
                    db, tx_connection,
                    """SELECT payload_hash, response::text AS response
                       FROM access_requests
                       WHERE actor_sub = :actor_sub
                       AND request_id = CAST(:request_id AS UUID)""",
                    request_params
                )

                previous = _records(previous_request)

                if len(previous) != 1:
                    raise RuntimeError("Solicitud previa no encontrada")

                if previous[0]["payload_hash"] != payload_hash:
                    raise IdempotencyConflictError(
                        "El identificador ya fue usado con otros datos"
                    )

                cached = previous[0]["response"]

                if not isinstance(cached, str):
                    raise RuntimeError("Respuesta previa no disponible")

                response = json.loads(cached)

                if not isinstance(response, dict):
                    raise RuntimeError("Respuesta previa invalida")

                db.commit_transaction(**transaction)
                return response

        vehicle = _execute(
            db, tx_connection,
            """SELECT id, owner_name, active
               FROM vehicles
               WHERE plate = :plate
               FOR UPDATE""",
            [{"name": "plate", "value": {"stringValue": plate}}]
        )

        rows = _records(vehicle)
        vehicle_id = rows[0]["id"] if rows else None
        active = bool(rows[0]["active"]) if rows else False
        last_event = None

        if rows:
            previous = _execute(
                db, tx_connection,
                """SELECT event_type FROM access_events
                   WHERE plate = :plate
                   AND vehicle_id = :vehicle_id
                   AND authorized = TRUE
                   ORDER BY occurred_at DESC, event_id DESC
                   LIMIT 1""",
                [
                    {"name": "plate", "value": {"stringValue": plate}},
                    {"name": "vehicle_id", "value": {"longValue": vehicle_id}}
                ]
            )

            events = _records(previous)
            if events:
                last_event = events[0]["event_type"]

        authorized, reason = _access_decision(
            bool(rows), active, last_event, event_type
        )

        event_id = uuid.uuid4().hex[:24]

        inserted = _execute(
            db, tx_connection,
            """INSERT INTO access_events
               (event_id, vehicle_id, plate, event_type,
                gate_id, authorized, occurred_at,
                actor_sub, decision_reason)
               VALUES
               (:event_id, :vehicle_id, :plate, :event_type,
                :gate_id, :authorized, clock_timestamp(),
                :actor_sub, :decision_reason)
               RETURNING occurred_at::text AS occurred_at""",
            [
                {"name": "event_id", "value": {"stringValue": event_id}},
                {"name": "vehicle_id", "value":
                    {"longValue": vehicle_id}
                    if vehicle_id is not None else {"isNull": True}},
                {"name": "plate", "value": {"stringValue": plate}},
                {"name": "event_type", "value": {"stringValue": event_type}},
                {"name": "gate_id", "value": {"stringValue": gate_id}},
                {"name": "authorized", "value": {"booleanValue": authorized}},
                {
                    "name": "actor_sub",
                    "value": (
                        {"stringValue": actor_sub}
                        if actor_sub else {"isNull": True}
                    )
                },
                {
                    "name": "decision_reason",
                    "value": {"stringValue": reason}
                }
            ]
        )

        saved = _records(inserted)

        if len(saved) != 1:
            raise RuntimeError("No se pudo confirmar el evento")

        response = {
            "event_id": event_id,
            "plate": plate,
            "event_type": event_type,
            "gate_id": gate_id,
            "authorized": authorized,
            "decision": "ALLOW" if authorized else "DENY",
            "reason": reason,
            "owner_name": rows[0]["owner_name"] if authorized and rows else None,
            "occurred_at": saved[0]["occurred_at"],
            "persistence_completed": True
        }

        if request_params is not None:
            stored = _execute(
                db, tx_connection,
                """UPDATE access_requests
                   SET response = CAST(:response AS JSONB)
                   WHERE actor_sub = :actor_sub
                   AND request_id = CAST(:request_id AS UUID)""",
                request_params + [
                    {
                        "name": "response",
                        "value": {
                            "stringValue": json.dumps(response)
                        }
                    }
                ]
            )

            if stored.get("numberOfRecordsUpdated") != 1:
                raise RuntimeError("No se pudo conservar la respuesta")

        db.commit_transaction(**transaction)
        return response

    except Exception:
        try:
            db.rollback_transaction(**transaction)
        except Exception:
            print("transaction_rollback_failed")
        raise


def _access_decision(exists, active, last_event, event_type):
    if not exists:
        return False, "UNKNOWN_VEHICLE"

    inside = last_event == "ENTRY"

    if event_type == "ENTRY":
        if not active:
            return False, "VEHICLE_INACTIVE"

        if inside:
            return False, "ALREADY_INSIDE"

        return True, "ENTRY_ALLOWED"

    if not inside:
        return False, "EXIT_WITHOUT_ENTRY"

    return True, "EXIT_ALLOWED"


def list_events(client=None, plate=None):
    normalized_plate = None
    if plate is not None and not isinstance(plate, str):
        raise ValueError("plate debe ser texto")
    if plate is not None and str(plate).strip():
        normalized_plate = str(plate).upper().replace("-", "").strip()
        if not PLATE_PATTERN.fullmatch(normalized_plate):
            raise ValueError("plate debe contener entre 5 y 8 caracteres alfanumericos")
    db, connection = _database(client)
    _ensure_schema(db, connection)
    sql = """SELECT event_id, plate, event_type, gate_id,
        authorized, occurred_at FROM access_events"""
    parameters = []
    if normalized_plate:
        sql += " WHERE plate = :plate"
        parameters.append({"name": "plate", "value": {"stringValue": normalized_plate}})
    result = _execute(db, connection, sql + " ORDER BY occurred_at DESC LIMIT 25", parameters)
    return _records(result)


def _user_groups(claims):
    raw = claims.get("cognito:groups", [])

    if isinstance(raw, str):
        raw = raw.strip()
        try:
            raw = json.loads(raw)
        except ValueError:
            if raw.startswith("[") and raw.endswith("]"):
                raw = raw[1:-1].strip()
            raw = re.split(r"[,\s]+", raw) if raw else []

    if not isinstance(raw, list):
        return set()

    return {
        group for group in raw
        if isinstance(group, str)
    }


def _valid_request_id(value):
    if not isinstance(value, str) or not value.strip():
        return False

    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def lambda_handler(event, context):
    try:
        request_context = event.get("requestContext", {})
        claims = request_context.get("authorizer", {}).get("jwt", {}).get("claims", {})

        if not claims.get("sub") or claims.get("token_use") != "access":
            return _response(401, {"error": "Autenticacion requerida"})

        groups = _user_groups(claims)
        is_admin = "administradores" in groups
        is_operator = "operadores" in groups

        if not (is_admin or is_operator):
            return _response(403, {"error": "Usuario sin permisos asignados"})

        method = request_context.get("http", {}).get("method", "POST")

        if method not in {"GET", "POST"}:
            return _response(405, {"error": "Metodo no permitido"})

        if method == "GET":
            return _response(200, {"events": list_events(plate=(event.get("queryStringParameters") or {}).get("plate"))})
        payload = _parse_body(event)
        if payload.get("action") == "register_vehicle":
            if not is_admin:
                return _response(403, {"error": "Solo administradores pueden registrar vehiculos"})
            if not _valid_request_id(payload.get("request_id")):
                return _response(422, {
                    "error": "request_id debe ser un UUID valido"
                })

            return _response(
                201,
                register_vehicle(payload, actor_sub=claims["sub"])
            )
        action = payload.get("action", "record_access")

        if action in ("deactivate_vehicle", "reactivate_vehicle"):
            if not is_admin:
                return _response(403, {
                    "error": "Solo administradores pueden modificar el estado"
                })

            if not _valid_request_id(payload.get("request_id")):
                return _response(422, {
                    "error": "request_id debe ser un UUID valido"
                })

            return _response(
                200,
                set_vehicle_active(
                    payload,
                    action == "reactivate_vehicle",
                    actor_sub=claims["sub"]
                )
            )

        if action != "record_access":
            return _response(422, {"error": "Operacion no reconocida"})

        request_id = payload.get("request_id")

        if not _valid_request_id(request_id):
            return _response(422, {
                "error": "request_id debe ser un UUID valido"
            })

        return _response(
            200,
            record_access(payload, actor_sub=claims["sub"])
        )
    except IdempotencyConflictError as error:
        return _response(409, {"error": str(error)})
    except VehicleNotFoundError as error:
        return _response(404, {"error": str(error)})
    except DuplicateVehicleError as error:
        return _response(409, {"error": str(error)})
    except (TypeError, ValueError, json.JSONDecodeError) as error:
        return _response(422, {"error": str(error)})
    except Exception as error:
        print("database_error:", type(error).__name__)
        return _response(503, {"error": "No fue posible acceder a la base de datos"})
