# ARTECO - Control de Acceso Vehicular

Sistema académico de control de acceso vehicular basado en una arquitectura
serverless de AWS, infraestructura como código y automatización CI/CD.

## Estado actual

- DEV: desplegado y funcional.
- QA y PROD: configurados, pendientes de despliegue y validación.
- Código integrado en main.
- 133 pruebas automatizadas de regresión aprobadas.
- GitHub Actions y autenticación AWS OIDC verificados.
- Notificación real por WhatsApp comprobada.

## Aplicación desplegada

https://d3k7qkn26swrpb.cloudfront.net

## Funcionalidades

- Gestión de vehículos, propietarios y conductores.
- Registro y autorización de conductores.
- Reconocimiento automático de placas.
- Consulta de DNI y CE mediante Factiliza.
- Verificación facial asistida por Amazon Rekognition.
- Control de ingresos y salidas.
- Historial de accesos y auditoría.
- Registro de teléfonos y consentimiento.
- Alertas por WhatsApp ante incidentes confirmados de identidad.
- Autenticación y autorización mediante Amazon Cognito.

## Arquitectura AWS

| Servicio | Responsabilidad |
|---|---|
| CloudFront | Distribución HTTPS del frontend |
| Amazon S3 | Frontend y almacenamiento privado de evidencias |
| API Gateway HTTP API | Exposición de rutas protegidas mediante JWT |
| AWS Lambda | Procesamiento de la lógica del sistema |
| Amazon Cognito | Autenticación de usuarios |
| Aurora PostgreSQL | Persistencia de datos |
| RDS Data API | Acceso a la base de datos desde Lambda |
| Amazon Rekognition | Reconocimiento de placas y comparación facial |
| Amazon EventBridge | Ejecución programada de alertas |
| Amazon SQS y DLQ | Procesamiento asíncrono de archivos |
| Amazon SNS | Alertas operativas |
| AWS Secrets Manager | Protección de credenciales |
| AWS IAM | Permisos y control de acceso |
| AWS KMS | Cifrado de recursos |
| Amazon CloudWatch | Logs y observabilidad |
| Amazon VPC | Aislamiento de la base de datos |

## Integraciones externas

- Factiliza: consulta documental de DNI y CE.
- Twilio Sandbox: notificaciones mediante WhatsApp.

## Base de datos

Aurora PostgreSQL contiene 11 tablas:

1. vehicles
2. drivers
3. vehicle_drivers
4. access_events
5. access_requests
6. vehicle_audit
7. driver_audit
8. driver_face_references
9. vehicle_alert_contacts
10. whatsapp_alerts
11. schema_migrations

## Infraestructura como código

- Terraform: aprovisionamiento y configuración de AWS.
- Ansible: publicación del frontend.
- GitHub Actions: pruebas, validación y planes de infraestructura.
- OIDC: autenticación del pipeline con AWS.

Los despliegues se ejecutan de manera controlada.
Una fusión con main no ejecuta automáticamente Terraform apply.

## Validación local

```powershell
python -m unittest discover -s tests -v
node --check frontend/app.js
terraform -chdir=terraform fmt -check
terraform -chdir=terraform init -backend=false
terraform -chdir=terraform validate
python scripts/validate_environment_promotion.py
```

## Estructura del repositorio

```text
frontend/           Interfaz web HTML, CSS y JavaScript
lambda/             Funciones del sistema
database/           Migraciones PostgreSQL
terraform/          Infraestructura AWS
ansible/            Automatización del frontend
environments/       Configuración DEV, QA y PROD
tests/              Pruebas automatizadas
docs/               Documentación técnica
.github/workflows/  Pipelines CI/CD
```

## Documentación

- [Arquitectura y alcance actual](docs/ARTECO.md)
- [Ambientes](docs/ENVIRONMENTS.md)
- [Promoción de cambios](docs/PROMOTION.md)
- [Pruebas de funcionamiento](docs/SMOKE_TESTS.md)
- [Cierre de infraestructura](docs/DESTROY.md)
- [Evidencias históricas](docs/EVIDENCE.md)

## Limitaciones

La verificación facial es asistida y no incluye prueba de vida.
WhatsApp utiliza un entorno Sandbox.
QA y PROD todavía no han sido validados mediante despliegues reales.
El sistema corresponde a una implementación académica en DEV,
no a una certificación de preparación para producción.
