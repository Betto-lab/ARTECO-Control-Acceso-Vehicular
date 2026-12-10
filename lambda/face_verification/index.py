"""Verificacion facial asistida de ARTECO."""

import base64
import binascii
import json
import os
import re

MAX_IMAGE_BYTES = 2 * 1024 * 1024
THRESHOLD = 90.0

PLATE_PATTERN = re.compile(
    r"^(?:[A-Z][A-Z0-9]{2}-?[0-9]{3}"
    r"|[A-Z]{2}-?[0-9]{4}"
    r"|[0-9]{4}-?[A-Z0-9][A-Z]"
    r"|[A-Z]{3}-?[0-9]{4}"
    r"|[0-9]{3}-?[A-Z]{3})$",
    re.ASCII | re.IGNORECASE
)


def normalize_plate(value):
    if not isinstance(value, str):
        return ""
    value = value.strip()
    if not PLATE_PATTERN.fullmatch(value):
        return ""
    return value.upper().replace("-", "")


def response(status, payload):
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Cache-Control": "no-store"
        },
        "body": json.dumps(payload)
    }


def is_verified(face_matches, threshold=THRESHOLD):
    return any(
        match.get("Similarity", 0) >= threshold
        for match in face_matches
    )


def evaluate_faces(result):
    matches = result.get("FaceMatches", [])
    unmatched = result.get("UnmatchedFaces", [])

    if len(matches) + len(unmatched) != 1:
        return {
            "verified": False,
            "similarity": None,
            "reason": "SINGLE_FACE_REQUIRED"
        }

    similarity = float(matches[0]["Similarity"]) if matches else 0.0
    verified = is_verified(matches)

    return {
        "verified": verified,
        "similarity": round(similarity, 2),
        "reason": "MATCH" if verified else "NO_MATCH"
    }




def revoke_reference(payload, plate, actor_sub):
    import boto3

    kind = payload.get("document_type")
    number = payload.get("document_number")

    if (
        kind not in ("DNI", "CE")
        or not isinstance(number, str)
        or not re.fullmatch(
            r"[0-9]{8}" if kind == "DNI" else r"[0-9]{9}",
            number
        )
    ):
        return response(422, {"error": "Documento invalido"})

    db = boto3.client("rds-data")

    connection = {
        "resourceArn": os.environ["DB_CLUSTER_ARN"],
        "secretArn": os.environ["DB_SECRET_ARN"],
        "database": os.environ["DB_NAME"]
    }

    result = db.execute_statement(
        **connection,
        sql="""UPDATE driver_face_references fr
               SET revoked_at = COALESCE(
                       fr.revoked_at, CURRENT_TIMESTAMP),
                   revoked_by = COALESCE(fr.revoked_by, :actor)
               FROM drivers d, vehicle_drivers vd, vehicles v
               WHERE fr.driver_id = d.id
                 AND vd.driver_id = d.id
                 AND vd.vehicle_id = v.id
                 AND v.plate = :plate
                 AND d.document_type = :kind
                 AND d.document_number = :number
               RETURNING fr.driver_id,
                         fr.object_key,
                         fr.object_version_id,
                         fr.deleted_at IS NOT NULL""",
        parameters=[
            {"name": "plate", "value": {"stringValue": plate}},
            {"name": "kind", "value": {"stringValue": kind}},
            {"name": "number", "value": {"stringValue": number}},
            {"name": "actor", "value": {"stringValue": actor_sub}}
        ]
    )

    rows = result.get("records", [])

    if not rows:
        return response(404, {
            "error": "No existe una referencia vinculada"
        })

    driver_id = rows[0][0]["longValue"]
    key = rows[0][1]["stringValue"]
    version = rows[0][2]["stringValue"]
    deleted = rows[0][3]["booleanValue"]

    if deleted:
        return response(200, {
            "revoked": True,
            "deleted": True
        })

    prefix = "evidence/face-references/drivers/" + str(driver_id) + "/"

    if not re.fullmatch(
        re.escape(prefix) + r"[a-f0-9]{32}\.jpg", key
    ):
        raise RuntimeError("Invalid reference key")

    if not version or version == "null":
        raise RuntimeError("Invalid reference version")

    boto3.client("s3").delete_object(
        Bucket=os.environ["EVIDENCE_BUCKET"],
        Key=key,
        VersionId=version
    )

    db.execute_statement(
        **connection,
        sql="""UPDATE driver_face_references
               SET deleted_at = CURRENT_TIMESTAMP
               WHERE driver_id = :driver
                 AND object_key = :key
                 AND object_version_id = :version
                 AND revoked_at IS NOT NULL""",
        parameters=[
            {"name": "driver", "value": {"longValue": driver_id}},
            {"name": "key", "value": {"stringValue": key}},
            {"name": "version", "value": {"stringValue": version}}
        ]
    )

    return response(200, {
        "revoked": True,
        "deleted": True
    })


def register_reference(db, sdk, plate, driver_id, image, actor_sub):
    import uuid

    if not image.startswith(bytes.fromhex("FFD8FF")):
        return response(422, {
            "error": "Capture una fotografia JPEG"
        })

    detected = sdk.client("rekognition").detect_faces(
        Image={"Bytes": image},
        Attributes=["DEFAULT"]
    )

    if len(detected.get("FaceDetails", [])) != 1:
        return response(422, {
            "error": "Debe aparecer un solo rostro en la captura"
        })

    bucket = os.environ["EVIDENCE_BUCKET"]

    key = (
        "evidence/face-references/drivers/"
        + str(driver_id) + "/" + uuid.uuid4().hex + ".jpg"
    )

    s3 = sdk.client("s3")

    uploaded = s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=image,
        ContentType="image/jpeg",
        IfNoneMatch="*"
    )

    version_id = uploaded.get("VersionId")

    if not version_id or version_id == "null":
        raise RuntimeError("Versioned storage required")

    result = db.execute_statement(
        resourceArn=os.environ["DB_CLUSTER_ARN"],
        secretArn=os.environ["DB_SECRET_ARN"],
        database=os.environ["DB_NAME"],
        sql="""INSERT INTO driver_face_references
               (driver_id, object_key, object_version_id,
                consent_actor_sub, expires_at)
               SELECT d.id, :key, :version, :actor,
                      CURRENT_TIMESTAMP + INTERVAL '24 hours'
               FROM drivers d
               JOIN vehicle_drivers vd ON vd.driver_id = d.id
               JOIN vehicles v ON v.id = vd.vehicle_id
               WHERE d.id = :driver
                 AND v.plate = :plate
                 AND d.active = TRUE
                 AND vd.active = TRUE
                 AND v.active = TRUE
               ON CONFLICT (driver_id) DO UPDATE SET
                   object_key = EXCLUDED.object_key,
                   object_version_id = EXCLUDED.object_version_id,
                   consent_actor_sub = EXCLUDED.consent_actor_sub,
                   consent_at = CURRENT_TIMESTAMP,
                   expires_at = EXCLUDED.expires_at,
                   revoked_at = NULL,
                   revoked_by = NULL,
                   deleted_at = NULL
               WHERE driver_face_references.deleted_at IS NOT NULL""",
        parameters=[
            {"name": "driver", "value": {"longValue": driver_id}},
            {"name": "plate", "value": {"stringValue": plate}},
            {"name": "key", "value": {"stringValue": key}},
            {"name": "version", "value": {"stringValue": version_id}},
            {"name": "actor", "value": {"stringValue": actor_sub}}
        ]
    )

    affected = result.get("numberOfRecordsUpdated")

    if affected == 0:
        s3.delete_object(
            Bucket=bucket,
            Key=key,
            VersionId=version_id
        )

        return response(409, {
            "error": "Referencia existente o conductor no autorizado"
        })

    if affected != 1:
        raise RuntimeError("Reference registration uncertain")

    return response(201, {
        "driver_id": driver_id,
        "plate": plate,
        "registered": True,
        "validity_hours": 24,
        "access_authorized": False
    })


def lambda_handler(event, context):
    claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    )

    if not claims.get("sub") or claims.get("token_use") != "access":
        return response(401, {"error": "Autenticacion requerida"})

    groups = claims.get("cognito:groups", [])

    if isinstance(groups, str):
        try:
            groups = json.loads(groups)
        except ValueError:
            groups = re.split(r"[,\s]+", groups.strip("[] "))

    if not isinstance(groups, list) or not (
        "administradores" in groups or "operadores" in groups
    ):
        return response(403, {"error": "Usuario sin permisos"})

    try:
        payload = json.loads(event.get("body", "{}"))

        if not isinstance(payload, dict):
            raise ValueError("Solicitud invalida")

        plate = normalize_plate(payload.get("plate"))

        if not plate:
            return response(422, {"error": "Formato de placa invalido"})

        if payload.get("action") == "revoke_reference":
            if "administradores" not in groups:
                return response(403, {"error": "Solo administradores"})

            try:
                return revoke_reference(
                    payload, plate, claims["sub"]
                )
            except Exception as error:
                print("Reference removal error:", type(error).__name__)
                return response(503, {
                    "error": "Eliminacion no confirmada. Reintente."
                })

        if payload.get("consent") is not True:
            return response(422, {"error": "Consentimiento requerido"})

        action = payload.get("action", "verify")

        if action not in ("verify", "register_reference"):
            return response(422, {
                "error": "Operacion no reconocida"
            })

        if action == "register_reference":
            if "administradores" not in groups:
                return response(403, {
                    "error": "Solo administradores"
                })

            if (
                payload.get("enrollment_consent") is not True
                or payload.get("identity_checked") is not True
            ):
                return response(422, {
                    "error": "Confirme consentimiento y revision de identidad"
                })

        encoded = payload.get("image")

        if not isinstance(encoded, str):
            raise ValueError("Imagen requerida")

        if len(encoded) > 4 * ((MAX_IMAGE_BYTES + 2) // 3):
            return response(413, {"error": "Imagen demasiado grande"})

        image = base64.b64decode(encoded, validate=True)

        if not 0 < len(image) <= MAX_IMAGE_BYTES:
            return response(413, {"error": "Tamano de imagen invalido"})

        if not (
            image.startswith(bytes.fromhex("FFD8FF"))
            or image.startswith(bytes.fromhex("89504E470D0A1A0A"))
        ):
            raise ValueError("Imagen invalida")

    except (TypeError, ValueError, binascii.Error):
        return response(422, {"error": "Solicitud o imagen invalida"})

    try:
        driver_id = payload.get("driver_id")

        if type(driver_id) is not int or not 0 < driver_id <= 9223372036854775807:
            return response(422, {
                "error": "Seleccione un conductor autorizado"
            })

        import boto3

        db = boto3.client("rds-data")

        result = db.execute_statement(
            resourceArn=os.environ["DB_CLUSTER_ARN"],
            secretArn=os.environ["DB_SECRET_ARN"],
            database=os.environ["DB_NAME"],
            sql="""SELECT v.active,
                           d.active AS driver_active,
                           vd.active AS driver_authorized,
                           fr.object_key,
                           fr.object_version_id
                    FROM vehicles v
                    JOIN vehicle_drivers vd ON vd.vehicle_id = v.id
                    JOIN drivers d ON d.id = vd.driver_id
                    LEFT JOIN driver_face_references fr
                        ON fr.driver_id = d.id
                        AND fr.revoked_at IS NULL
                        AND fr.expires_at > CURRENT_TIMESTAMP
                    WHERE v.plate = :plate
                      AND d.id = :driver_id""",
            parameters=[
                {"name": "plate", "value": {"stringValue": plate}},
                {"name": "driver_id", "value": {"longValue": driver_id}}
            ],
            formatRecordsAs="JSON"
        )

        vehicles = json.loads(result.get("formattedRecords", "[]"))

        if not vehicles:
            return response(404, {
                "error": "Conductor no vinculado al vehiculo"
            })

        if vehicles[0]["active"] is not True:
            return response(422, {"error": "Vehiculo inactivo"})

        bucket = os.environ["EVIDENCE_BUCKET"]

        if not (
            vehicles[0]["driver_active"] is True
            and vehicles[0]["driver_authorized"] is True
        ):
            return response(403, {
                "error": "Conductor no autorizado"
            })

        if action == "register_reference":
            if vehicles[0].get("object_key"):
                return response(409, {
                    "error": "El conductor ya tiene una referencia vigente"
                })

            return register_reference(
                db, boto3, plate, driver_id, image, claims["sub"]
            )

        key = vehicles[0].get("object_key")

        prefix = "evidence/face-references/drivers/" + str(driver_id) + "/"

        if not isinstance(key, str) or not key.startswith(prefix):
            return response(404, {
                "error": "Sin referencia facial vigente. Use revision manual."
            })

        if not re.fullmatch(
            re.escape(prefix) + r"[a-f0-9]{32}\.jpg", key
        ):
            return response(422, {
                "error": "Referencia facial invalida"
            })

        reference = boto3.client("s3").get_object(
            Bucket=bucket,
            Key=key,
            VersionId=vehicles[0]["object_version_id"]
        )

        stream = reference["Body"]

        try:
            reference_bytes = stream.read(MAX_IMAGE_BYTES + 1)
        finally:
            stream.close()

        if not 0 < len(reference_bytes) <= MAX_IMAGE_BYTES:
            return response(422, {"error": "Referencia facial invalida"})

        result = boto3.client("rekognition").compare_faces(
            SourceImage={"Bytes": reference_bytes},
            TargetImage={"Bytes": image},
            SimilarityThreshold=0
        )

        evaluation = evaluate_faces(result)

        return response(200, {
            "plate": plate,
            "driver_id": driver_id,
            **evaluation,
            "threshold": THRESHOLD,
            "human_review_required": True,
            "access_authorized": False
        })

    except Exception as error:
        code = getattr(error, "response", {}).get(
            "Error", {}
        ).get("Code", "")

        if code == "NoSuchKey":
            return response(404, {
                "error": "Conductor sin referencia facial disponible"
            })

        if code in (
            "InvalidParameterException",
            "InvalidImageFormatException"
        ):
            return response(422, {
                "error": "No se pudo analizar el rostro de la fotografia"
            })

        print("face_verification_error:", type(error).__name__)

        return response(503, {
            "error": "Verificacion facial no disponible"
        })
