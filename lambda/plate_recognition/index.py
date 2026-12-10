import base64
import binascii
import json
import re


PLATE_PATTERN = re.compile(r"^(?:[A-Z][A-Z0-9]{2}-?[0-9]{3}|[A-Z]{2}-?[0-9]{4}|[0-9]{4}-?[A-Z0-9][A-Z]|[A-Z]{3}-?[0-9]{4}|[0-9]{3}-?[A-Z]{3})$", re.ASCII | re.IGNORECASE)


def normalize_plate(value):
    if not isinstance(value, str):
        return ""
    value = value.strip()
    if not PLATE_PATTERN.fullmatch(value):
        return ""
    return value.upper().replace("-", "")


MAX_IMAGE_BYTES = 2 * 1024 * 1024


def response(status, payload):
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Cache-Control": "no-store"
        },
        "body": json.dumps(payload)
    }


def plate_candidates(text_detections):
    candidates = {}

    for detection in text_detections:
        if detection.get("Type") not in ("LINE", "WORD"):
            continue

        confidence = detection.get("Confidence", 0)

        if confidence < 80:
            continue

        plate = normalize_plate(
            re.sub(r"[ \t]+", "-", detection.get("DetectedText", "").strip())
        )

        if plate:
            candidates[plate] = max(
                confidence,
                candidates.get(plate, 0)
            )

    return [
        {"plate": plate, "confidence": confidence}
        for plate, confidence in sorted(
            candidates.items(),
            key=lambda item: (-item[1], item[0])
        )
    ]


def select_plate(text_detections):
    candidates = plate_candidates(text_detections)
    return candidates[0] if len(candidates) == 1 else None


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
            raise ValueError("Utilice una imagen JPEG o PNG")

    except (ValueError, TypeError, AttributeError, binascii.Error):
        return response(422, {"error": "Imagen JPEG o PNG invalida"})

    try:
        import boto3

        result = boto3.client("rekognition").detect_text(
            Image={"Bytes": image}
        )

        candidates = plate_candidates(
            result.get("TextDetections", [])
        )

        if not candidates:
            return response(422, {
                "error": "No se detecto una placa reconocible"
            })

        return response(200, {
            "candidates": candidates,
            "ambiguous": len(candidates) > 1,
            "confirmation_required": True
        })

    except Exception as error:
        print("plate_recognition_error:", type(error).__name__)

        return response(503, {
            "error": "No fue posible analizar la imagen"
        })
