import json
import os
import re
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def response(status, data):
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Cache-Control": "no-store"
        },
        "body": json.dumps(data, ensure_ascii=False)
    }


def validate_document(kind, number):
    if not isinstance(number, str):
        return False

    patterns = {
        "DNI": r"[0-9]{8}",
        "CE": r"[0-9]{9}"
    }

    return (
        kind in patterns
        and re.fullmatch(patterns[kind], number) is not None
    )


def get_token():
    import boto3

    client = boto3.client("secretsmanager")

    result = client.get_secret_value(
        SecretId=os.environ["FACTILIZA_SECRET_ARN"]
    )

    secret = json.loads(result["SecretString"])

    token = secret["token"]

    if not isinstance(token, str) or not token.strip():
        raise ValueError("Invalid secret")

    return token.strip()


def lookup_document(kind, number):
    route = {"DNI": "dni", "CE": "cee"}[kind]

    url = (
        "https://api.factiliza.com/v1/"
        + route + "/info/" + number
    )

    request = Request(
        url,
        headers={
            "Authorization": "Bearer " + get_token(),
            "Accept": "application/json"
        },
        method="GET"
    )

    with build_opener(NoRedirect()).open(
        request, timeout=10
    ) as result:
        raw = result.read(65537)

    if len(raw) > 65536:
        raise ValueError("Invalid response size")

    payload = json.loads(raw)
    data = payload.get("data")

    if not isinstance(data, dict):
        raise ValueError("Invalid provider response")

    if data.get("numero") != number:
        raise ValueError("Document mismatch")

    names = data.get("nombres")

    if not isinstance(names, str) or not names.strip():
        raise ValueError("Missing names")

    clean = {}

    for key in ("nombres", "apellido_paterno", "apellido_materno"):
        value = data.get(key) or ""

        if not isinstance(value, str) or len(value) > 120:
            raise ValueError("Invalid name")

        clean[key] = value.strip()

    return {
        "document_type": kind,
        "document_number": number,
        "first_names": clean["nombres"],
        "paternal_surname": clean["apellido_paterno"],
        "maternal_surname": clean["apellido_materno"],
        "data_source": "FACTILIZA"
    }


def lambda_handler(event, context):
    claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    )

    if not claims.get("sub") or claims.get("token_use") != "access":
        return response(401, {"message": "Autenticacion requerida"})

    groups = claims.get("cognito:groups", [])

    if isinstance(groups, str):
        groups = re.findall(r"[A-Za-z0-9_-]+", groups)

    if not isinstance(groups, list) or "administradores" not in groups:
        return response(403, {"message": "Acceso restringido"})

    try:
        body = json.loads(event.get("body") or "{}")
    except (ValueError, TypeError):
        return response(400, {"message": "JSON invalido"})

    if not isinstance(body, dict):
        return response(400, {"message": "Solicitud invalida"})

    kind = body.get("document_type")
    number = body.get("document_number")

    if not isinstance(kind, str) or not validate_document(kind, number):
        return response(422, {"message": "Documento invalido"})

    if body.get("authorized_lookup") is not True:
        return response(422, {
            "message": "Confirme la autorizacion de consulta"
        })

    try:
        data = lookup_document(kind, number)

        print("Document lookup completed")

        return response(200, {"data": data})

    except HTTPError as error:
        if error.code == 404:
            return response(404, {
                "message": "Documento no encontrado"
            })

        if error.code == 429:
            return response(429, {
                "message": "Limite de consultas alcanzado"
            })

        return response(503, {
            "message": "Servicio de consulta no disponible"
        })

    except Exception as error:
        print("Lookup error:", type(error).__name__)

        return response(503, {
            "message": "Consulta no disponible. Use registro manual."
        })
