# Procedimiento controlado de eliminación

El cierre de un ambiente se realiza en dos etapas separadas: revisión del plan y ejecución manual autorizada. El repositorio solo automatiza la primera etapa para impedir eliminaciones accidentales.

## Antes de generar el plan

1. Confirmar el ambiente, la cuenta `755909808380` y la región `us-east-2`.
2. Descargar o exportar la información que deba conservarse.
3. Revisar objetos y versiones en los buckets S3 del ambiente.
4. Confirmar si Aurora debe producir un snapshot final y registrar su identificador.
5. Verificar que no exista una demostración, prueba o exposición en curso.

## Evidencia sin eliminar recursos

Ejecutar `ARTECO - Plan de destrucción`, seleccionar el ambiente y escribir `PLAN-DESTROY`. El workflow autentica por OIDC, abre exclusivamente el state del ambiente y ejecuta `terraform plan -destroy`. Nunca ejecuta `terraform destroy` ni aplica el plan.

La evidencia debe incluir:

- identidad devuelta por STS;
- clave de state correspondiente al ambiente;
- resumen `Plan: 0 to add, 0 to change, N to destroy`;
- aprobación del responsable antes de cualquier eliminación real.

## Eliminación real al finalizar el curso

La ejecución real debe hacerse en una ventana controlada y con autorización explícita. Después de `terraform destroy`, revisar manualmente:

- snapshots finales y clústeres de Aurora;
- objetos, versiones y marcadores de eliminación de S3;
- distribuciones CloudFront deshabilitadas o pendientes de propagación;
- grupos de logs y alarmas de CloudWatch;
- suscripciones SNS y colas SQS;
- recursos con etiquetas `Project=arteco` y `Environment=<ambiente>`;
- state y archivo de bloqueo del ambiente.

## Criterio de cierre

El ambiente se considera cerrado cuando Terraform no reporta recursos administrados, la consola no muestra recursos facturables del ambiente y se conserva la evidencia de la revisión. Los snapshots que deban mantenerse deben registrarse con su costo y fecha de eliminación prevista.
