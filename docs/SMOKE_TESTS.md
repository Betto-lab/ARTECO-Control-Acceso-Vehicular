# Verificación postdespliegue

El workflow **ARTECO - Smoke test DEV** valida el sistema ya desplegado sin crear,
modificar ni eliminar recursos. Se ejecuta manualmente desde GitHub Actions y usa
OIDC para leer del state remoto las URL vigentes.

## Alcance

- Confirma que CloudFront entregue el HTML de ARTECO con estado HTTP 200.
- Consulta el endpoint de demostración con una placa inexistente y confirma una
  respuesta JSON válida con la colección `events`.
- Falla explícitamente ante errores de red, contenido inesperado o respuestas que
  no sean JSON.

La consulta usa `GET` y una placa reservada (`SMOKE000`), por lo que no genera
vehículos ni eventos de acceso. El workflow tampoco ejecuta `terraform plan`,
`apply` o `destroy`.

## Ejecución local

```bash
python scripts/smoke_test_deployment.py \
  --frontend-url https://URL-CLOUDFRONT \
  --api-url https://URL-API/demo/vehicle-access
```

La evidencia válida es el run exitoso, junto con los dos resultados `[PASS]`.
