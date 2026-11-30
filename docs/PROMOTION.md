# Promoción controlada de ambientes

Este procedimiento define cómo llevar una versión de ARTECO desde DEV hacia
QA y PROD sin mezclar estado, credenciales ni redes. La promoción del código no
equivale a un despliegue automático: cada `apply` requiere una ejecución manual
y una revisión de costo.

## Flujo de ramas

1. Una rama de trabajo abre un pull request hacia `development`.
2. `Validate ARTECO` y `ARTECO - Control de promoción` deben finalizar en verde.
3. La versión aprobada se planifica en el GitHub Environment `qa`.
4. La promoción a producción se realiza mediante un pull request de
   `development` hacia `main`.
5. El plan de PROD se revisa antes de autorizar cualquier `apply` manual.

## Controles obligatorios

| Control | DEV | QA | PROD |
|---|---|---|---|
| GitHub Environment | `dev` | `qa` | `prod` |
| State S3 | `arteco/dev/terraform.tfstate` | `arteco/qa/terraform.tfstate` | `arteco/prod/terraform.tfstate` |
| CIDR | `10.10.0.0/16` | `10.20.0.0/16` | `10.30.0.0/16` |
| Rama autorizada | `development` | integración aprobada | `main` |
| Apply automático | No | No | No |

Los roles OIDC de QA y PROD deben usar las políticas de confianza y state
versionadas en `docs/iam/`. Ningún ambiente puede asumir el rol o modificar el
state de otro.

## Verificación previa

Desde la raíz del repositorio:

```powershell
python scripts/validate_environment_promotion.py
python -m unittest discover -s tests -v
terraform fmt -check -recursive
terraform -chdir=terraform init -backend=false -input=false
terraform -chdir=terraform validate
```

Después se ejecuta manualmente `ARTECO - Plan por ambiente` para QA o PROD. El
revisor debe guardar evidencia de la identidad STS, el resumen del plan y la
clave de state seleccionada.

## Criterios de aprobación

- Todos los checks del pull request están en verde.
- No hay cambios destructivos inesperados en el plan.
- El presupuesto y el período temporal del despliegue están definidos.
- Existe una persona responsable de capturar evidencia y ejecutar el cierre.
- El procedimiento de `docs/DESTROY.md` fue revisado antes del `apply`.

Si cualquiera de estos criterios falla, la promoción se detiene y no se
ejecuta `apply`.
