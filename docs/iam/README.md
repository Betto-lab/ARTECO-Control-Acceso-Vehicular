# Permisos de despliegue Terraform para DEV

`ARTECO-Terraform-Deploy-Dev.json` es la política candidata para que el rol
`arteco-github-actions-dev` pueda crear y destruir la infraestructura definida
en `terraform/` para la cuenta `755909808380` y la región `us-east-2`.

La política de despliegue es independiente de las políticas existentes de
estado remoto y lectura. No concede acceso al rol antiguo
`arteco-github-actions-terraform`.

`ARTECO-Terraform-Budget-Dev.json` documenta la política separada para el
presupuesto existente. La importación de Terraform también lee sus etiquetas,
por lo que requiere `budgets:ListTagsForResource` sobre ese presupuesto.

`ARTECO-Frontend-Deploy-Dev.json` propone una política separada para publicar
el frontend en DEV. El intento de `apply` del 26 de noviembre falló porque la
política real adjunta al rol aún no tiene permisos para crear el bucket S3,
crear el control de acceso de CloudFront ni actualizar el ciclo de vida S3.

## Uso controlado

1. Revisar la política antes de adjuntarla.
2. Adjuntarla únicamente a `arteco-github-actions-dev`.
3. Ejecutar el workflow manual desde la rama `development`.
4. Para adoptar el presupuesto creado en consola, seleccionar
   `import-budget` y escribir `IMPORT`. Esta operación no crea infraestructura.
5. Ejecutar `destroy` al terminar la demostración.
6. Confirmar que el state no contiene recursos y retirar la política de
   despliegue si ya no se necesita.

La primera ejecución puede revelar alguna acción de lectura adicional exigida
por el proveedor AWS. Si ocurre, se debe agregar solo la acción indicada por el
error, volver a validar y documentar el cambio.

## Confianza OIDC por ambiente

`ARTECO-OIDC-Trust-QA.json` y `ARTECO-OIDC-Trust-PROD.json` separan la identidad
de GitHub por Environment. Cada política conserva el proveedor OIDC y los
identificadores del repositorio ya validados en DEV, pero acepta únicamente el
subject de su propio ambiente. No deben adjuntarse al rol DEV ni al rol antiguo.
