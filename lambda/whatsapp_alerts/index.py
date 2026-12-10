import os
import re
import json
import base64
import urllib.request
import urllib.parse
import urllib.error


class NoRedirect(urllib.request.HTTPRedirectHandler):

    def redirect_request(self, *args, **kwargs):
        return None


def send_whatsapp(config, phone, message):
    sid = config["account_sid"]
    token = config["auth_token"]
    sender = config["sender"]

    if not re.fullmatch(r"AC[a-fA-F0-9]{32}", sid):
        raise ValueError("Invalid account SID")

    if not re.fullmatch(r"\+[1-9][0-9]{7,14}", phone):
        raise ValueError("Invalid recipient")

    if sender != "whatsapp:+14155238886":
        raise ValueError("Invalid sandbox sender")

    credentials = base64.b64encode(
        (sid + ":" + token).encode()
    ).decode()

    data = urllib.parse.urlencode({
        "From": sender,
        "To": "whatsapp:" + phone,
        "Body": message
    }).encode()

    request = urllib.request.Request(
        "https://api.twilio.com/2010-04-01/Accounts/"
        + sid + "/Messages.json",
        data=data,
        headers={
            "Authorization": "Basic " + credentials,
            "Content-Type": "application/x-www-form-urlencoded"
        },
        method="POST"
    )

    opener = urllib.request.build_opener(NoRedirect())

    with opener.open(request, timeout=10) as result:
        body = json.loads(result.read(65536))

    message_id = body.get("sid", "")

    if not re.fullmatch(r"SM[a-fA-F0-9]{32}", message_id):
        raise RuntimeError("Invalid message SID")

    return message_id


def lambda_handler(event, context):
    import boto3

    db = boto3.client("rds-data")

    connection = {
        "resourceArn": os.environ["DB_CLUSTER_ARN"],
        "secretArn": os.environ["DB_SECRET_ARN"],
        "database": os.environ["DB_NAME"]
    }

    def execute(sql, parameters=None):
        return db.execute_statement(
            **connection,
            sql=sql,
            parameters=parameters or []
        )

    execute("""UPDATE whatsapp_alerts
               SET status = 'UNKNOWN', updated_at = NOW()
               WHERE status = 'SENDING'
               AND updated_at < NOW() - INTERVAL '5 minutes'""")

    execute("""UPDATE whatsapp_alerts
               SET status = 'FAILED', updated_at = NOW()
               WHERE status = 'PENDING'
               AND (
                   created_at < NOW() - INTERVAL '10 minutes'
                   OR NOT EXISTS (
                       SELECT 1 FROM vehicle_alert_contacts c
                       WHERE c.vehicle_id = whatsapp_alerts.vehicle_id
                       AND c.active = TRUE
                   )
               )""")

    pending = execute("""SELECT event_id FROM whatsapp_alerts
                         WHERE status = 'PENDING'
                         LIMIT 1""")

    if not pending.get("records"):
        return {"processed": 0}

    secret = boto3.client("secretsmanager").get_secret_value(
        SecretId=os.environ["TWILIO_SECRET_ARN"]
    )

    config = json.loads(secret["SecretString"])

    claimed = execute("""WITH candidate AS (
        SELECT a.event_id, c.phone, e.plate, e.gate_id,
               TO_CHAR(
                   e.occurred_at AT TIME ZONE 'America/Lima',
                   'DD/MM/YYYY HH24:MI:SS'
               ) AS occurred_at
        FROM whatsapp_alerts a
        JOIN vehicle_alert_contacts c
            ON c.vehicle_id = a.vehicle_id AND c.active
        JOIN access_events e ON e.event_id = a.event_id
        WHERE a.status = 'PENDING'
          AND e.authorized = FALSE
          AND e.event_type = 'EXIT'
          AND e.decision_reason = 'EXIT_IDENTITY_INCIDENT'
        ORDER BY a.created_at
        LIMIT 1
        FOR UPDATE OF a SKIP LOCKED
    )
    UPDATE whatsapp_alerts a
    SET status = 'SENDING', updated_at = NOW()
    FROM candidate c
    WHERE a.event_id = c.event_id
    RETURNING a.event_id, c.phone, c.plate,
              c.gate_id, c.occurred_at""")

    rows = claimed.get("records", [])

    if not rows:
        return {"processed": 0}

    event_id, phone, plate, gate, occurred_at = [
        field["stringValue"] for field in rows[0]
    ]

    message = (
        "ARTECO - ALERTA DE SEGURIDAD\n\n"
        "Se registro un intento de salida no autorizado.\n"
        f"Placa: {plate}\n"
        f"Puerta: {gate}\n"
        f"Fecha y hora: {occurred_at}\n"
        "Motivo: incidente de identidad confirmado por seguridad.\n\n"
        "Comuniquese con la administracion del condominio."
    )

    provider_id = None

    try:
        provider_id = send_whatsapp(config, phone, message)
        status = "ACCEPTED"

    except urllib.error.HTTPError as error:
        status = (
            "FAILED"
            if 400 <= error.code < 500 and error.code != 408
            else "UNKNOWN"
        )
        print("WhatsApp HTTP error:", error.code)

    except Exception as error:
        status = "UNKNOWN"
        print("WhatsApp error:", type(error).__name__)

    execute("""UPDATE whatsapp_alerts
               SET status = :status,
                   provider_message_id = :provider,
                   updated_at = NOW()
               WHERE event_id = :event
                 AND status = 'SENDING'""",
        [
            {"name": "status",
             "value": {"stringValue": status}},
            {"name": "provider",
             "value": (
                 {"stringValue": provider_id}
                 if provider_id else {"isNull": True}
             )},
            {"name": "event",
             "value": {"stringValue": event_id}}
        ]
    )

    return {"processed": 1, "status": status}
