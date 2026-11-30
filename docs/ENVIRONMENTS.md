# Ambientes y capacidad objetivo

ARTECO mantiene tres ambientes separados por variables, estado remoto y GitHub Environment. La existencia del código de un ambiente no autoriza su despliegue: `apply` permanece como una acción controlada para evitar gastos accidentales.

| Ambiente | Rama objetivo | Estado remoto | Capacidad y costo |
|---|---|---|---|
| DEV | `development` | `arteco/dev/terraform.tfstate` | Desplegado para demostración. Sin NAT ni endpoint SQS; Aurora se habilita solo durante pruebas controladas. |
| QA | rama de integración aprobada | `arteco/qa/terraform.tfstate` | Planificable con componentes administrados y sin recursos horarios costosos por defecto. |
| PROD | `main` | `arteco/prod/terraform.tfstate` | Diseño de producción con Aurora, Lambda en VPC, endpoint SQS y dos NAT Gateway. No se aplica en la cuenta académica sin aprobación de costo. |

## Supuestos de servicio

- Carga normal: 10 usuarios concurrentes.
- Carga pico esperada: 30 usuarios concurrentes.
- Umbral para revisar capacidad: 50 usuarios concurrentes sostenidos.
- Disponibilidad objetivo de producción: 99.5 % mensual.
- Latencia objetivo de la API: percentil 95 menor o igual a 2 segundos para registro y consulta de acceso.
- Recuperación objetivo: RTO de 4 horas y RPO de 24 horas.

Estos valores son supuestos iniciales para estimar costos y deben comprobarse con métricas reales de API Gateway, Lambda, Aurora y CloudWatch antes de redimensionar.

## Controles de despliegue

1. Cada GitHub Environment debe restringirse a su rama y definir `AWS_ROLE_ARN` y `AWS_REGION`.
2. Cada rol OIDC debe confiar únicamente en el repositorio y su ambiente correspondiente.
3. El workflow `ARTECO - Plan por ambiente` solo ejecuta `terraform plan`; nunca ejecuta `apply`.
4. DEV, QA y PROD usan claves de estado distintas para impedir que un ambiente modifique otro.
5. PROD conserva protección contra borrado de Aurora y requiere una decisión explícita de costo antes del despliegue.

## Estrategia de demostración

La evidencia académica debe mostrar DEV funcionando, los planes separados de QA y PROD, las restricciones de GitHub Environments y el procedimiento documentado de destrucción. QA y PROD no necesitan permanecer desplegados para demostrar que el diseño es reproducible.
