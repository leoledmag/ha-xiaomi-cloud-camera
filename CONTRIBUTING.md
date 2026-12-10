# Cómo contribuir

¡Gracias por ayudar! Las contribuciones son bienvenidas en español o en inglés.

## Informar de un problema o de un modelo nuevo

- **Error:** usa la plantilla *Informe de error* e incluye los diagnósticos de la integración.
- **Modelo probado:** usa la plantilla *Modelo de cámara* (funcione o no), con el modelo
  (`xxx.camera.xxx`) y el firmware.
- **Seguridad:** no abras una issue pública; sigue [`SECURITY.md`](SECURITY.md).

Antes de adjuntar logs o diagnósticos, revisa que no contengan tokens, contraseñas, correos ni
números de serie. La integración los enmascara, pero compruébalo.

## Enviar cambios

1. Crea una rama desde `main` y haz commits pequeños y descriptivos.
2. Prepara el entorno y pasa las comprobaciones:

   ```bash
   python -m venv .venv && . .venv/bin/activate
   pip install -r requirements_test.txt
   ruff check . && ruff format --check .
   pytest -q
   ```

   Para el servicio en Go del complemento (`streamer/`):

   ```bash
   cd streamer && gofmt -l . && go vet ./... && go test -race ./...
   ```

3. Abre un pull request explicando qué cambia y cómo lo has probado.

## Normas

- **Nunca** subas credenciales, tokens, capturas de tráfico ni APKs. No los escribas en los logs:
  enmascáralos.
- No copies código de otros proyectos sin respetar su licencia; anota la atribución en `NOTICE`.
- Si algo no se puede hacer, dilo claramente: no dejes código que aparente funcionar.
- Los textos de la interfaz van en `strings.json` y en `translations/` (inglés y español).

## Publicar una versión (mantenedores)

1. Actualiza `version` en `custom_components/xiaomi_cloud_camera/manifest.json` (y en
   `xiaomi_cloud_streamer/config.yaml` si cambia el complemento) y `CHANGELOG.md`.
2. Fusiona en `main`, crea la etiqueta `vX.Y.Z` y súbela. El flujo *Publicar versión* crea la
   release de GitHub con el zip de la integración.
