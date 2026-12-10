# ARTECO - Documentación técnica actualizada

## Arquitectura desplegada

Región AWS: us-east-2.

El navegador obtiene el frontend mediante CloudFront y S3 privado.
Las solicitudes de negocio se realizan directamente a API Gateway,
utilizando tokens JWT emitidos por Amazon Cognito.

Las funciones Lambda de DEV operan fuera de la VPC y acceden a
Aurora PostgreSQL mediante RDS Data API. La base de datos permanece
dentro de la red privada.

## Flujo de acceso vehicular

1. El usuario inicia sesión.
2. Se identifica la placa del vehículo.
3. Se consulta su registro y conductores autorizados.
4. Se verifica documentalmente la identidad.
5. La comparación facial proporciona evidencia complementaria.
6. Se autoriza o deniega el acceso.
7. Se registra el evento con trazabilidad e idempotencia.

## Flujo de WhatsApp

Ante un incidente de identidad confirmado durante una salida:

1. La Lambda de acceso registra el evento denegado.
2. Se crea una alerta pendiente si existe un contacto activo.
3. EventBridge invoca la Lambda de WhatsApp cada minuto.
4. La función consulta las alertas pendientes en Aurora.
5. Recupera las credenciales desde Secrets Manager.
6. Envía la notificación mediante la API de Twilio.
7. Registra el resultado del envío.

La aceptación del mensaje por Twilio no equivale necesariamente
a su entrega. No se dispone todavía de un webhook de confirmación.

## Corrección IAM del pipeline

Fecha: 10 de diciembre de 2026.

Rol: arteco-github-actions-dev.

Política inline: ARTECO-Dev-IntegrationRead.

| Recurso | Permisos incorporados |
|---|---|
| Secretos Factiliza y Twilio | secretsmanager:DescribeSecret, secretsmanager:GetResourcePolicy |
| Rol documental DEV | iam:GetRolePolicy, iam:ListRolePolicies |
| Regla EventBridge de WhatsApp DEV | events:DescribeRule, events:ListTargetsByRule, events:ListTagsForResource |

Los permisos se limitaron a los ARN de los recursos correspondientes.
La nueva política no concede GetSecretValue ni permisos administrativos.

La política fue incorporada mediante AWS CloudShell y sus siete acciones
fueron verificadas mediante el simulador IAM.

Esta configuración externa al Terraform principal debe mantenerse
documentada para reproducir el entorno.

## Evidencias de CI/CD

- Pull Request 31: integración en development.
- Pull Request 32: promoción a main.
- Validate ARTECO: ejecución 76 aprobada.
- AWS OIDC: ejecución 48 aprobada después de corregir IAM.

Pipeline AWS:
https://github.com/Betto-lab/ARTECO-Control-Acceso-Vehicular/actions/runs/48484228967

El último plan de GitHub Actions propuso 0 creaciones, 9 modificaciones
y 0 destrucciones. Las diferencias observadas corresponden a los hashes
de los paquetes Lambda y sus fechas de modificación.

La equivalencia del contenido de dichos paquetes queda pendiente de
verificación. No se ejecutó un apply por estas diferencias.

## Pendientes y limitaciones

- Confirmar equivalencia de los paquetes Lambda.
- Incorporar de forma reproducible la política externa del pipeline.
- Validar QA y PROD antes de desplegarlos.
- Sustituir Twilio Sandbox por un remitente de producción.
- Completar pruebas específicas de las nuevas alertas.
- Revisar retención, consentimiento y acceso a evidencias biométricas.
- Verificar la rotación de credenciales externas.
- Controlar costos y eliminar recursos después de la sustentación,
  previa autorización.
