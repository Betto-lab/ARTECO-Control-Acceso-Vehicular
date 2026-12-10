
# Verificación postdespliegue

El workflow **ARTECO - Smoke test DEV** verifica el frontend y
la protección de la API sin modificar los datos del sistema.

Se ejecuta manualmente desde GitHub Actions y utiliza OIDC
para consultar las salidas del state remoto.

## Alcance

- Frontend CloudFront disponible: HTTP 200.
- API vehicular sin autenticación: HTTP 401.
- Antigua ruta pública de demostración: HTTP 404.
- Validación del contenido HTML y de las respuestas JSON.
- Detección de errores de conexión.

## Ejecución local

```bash
python scripts/smoke_test_deployment.py \
  --frontend-url https://URL-CLOUDFRONT \
  --api-url https://URL-API/vehicle-access
```

## Evidencias

Los tres resultados deben mostrar PASS.

Las pruebas unitarias locales utilizan un servidor simulado.

La autenticación real mediante Cognito, el registro vehicular
y la persistencia en Aurora requieren pruebas de integración
posteriores al despliegue.

Estas comprobaciones no ejecutan terraform apply ni destroy.
