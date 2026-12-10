# Publicar en la tienda por defecto de HACS

Guía para pedir que **Xiaomi Cloud Camera** aparezca en HACS sin añadirla como repositorio
personalizado. La petición la debe hacer el **propietario** del repositorio.

## 1. Requisitos del repositorio (una vez)

En GitHub → *Settings* del repositorio:

- **About** (engranaje junto a *About* en la portada): descripción y temas (*topics*):
  `home-assistant`, `hacs`, `hacs-integration`, `homeassistant`, `home-assistant-addon`,
  `xiaomi`, `mi-home`, `miot`, `camera`, `cctv`, `p2p`, `go2rtc`.
- **General → Features:** *Issues* activado.
- **Security → Private vulnerability reporting:** activado (lo usa `SECURITY.md`).

Ya cumplido en el código: repositorio público, licencia Apache 2.0, `hacs.json`,
`manifest.json` completo, una sola integración en `custom_components/`, logotipo propio en
`custom_components/xiaomi_cloud_camera/brand/`, y las comprobaciones de HACS y hassfest **sin
excepciones** (flujo *Validate*).

## 2. Publicar una versión

HACS exige al menos una **release** de GitHub (no basta una etiqueta).

En GitHub: **Actions → Publicar versión → Run workflow** (rama `main`). El flujo toma la versión
de `manifest.json`, crea la etiqueta y la release con las notas de `CHANGELOG.md` y adjunta
`xiaomi_cloud_camera.zip`.

También se puede subir la etiqueta a mano:

```bash
git tag 2026.12.0
git push origin 2026.12.0
```

## 3. Pedir la inclusión

1. Haz un *fork* de [hacs/default](https://github.com/hacs/default) con tu cuenta personal (no de
   una organización: el PR debe ser editable por los revisores).
2. En tu fork, crea una rama nueva desde `master`.
3. Edita el archivo `integration` y añade, **en orden alfabético**, la línea:

   ```
   "leoledmag/ha-xiaomi-cloud-camera",
   ```

4. Abre el pull request hacia `hacs/default` rellenando **toda** la plantilla (enlace a la release,
   a la última ejecución correcta de HACS Action y de hassfest).
5. La revisión puede tardar semanas o meses. Si la ponen en borrador, corrige lo que pidan y
   márcala como lista.

## Qué no es posible

- **Integración oficial de Home Assistant (core):** no es viable. Usa una API no pública de Xiaomi
  obtenida por ingeniería inversa, y core exige librerías publicadas en PyPI y APIs estables.
- **Tienda oficial de complementos:** no existe una tienda abierta a terceros. El complemento se
  instala añadiendo este repositorio en la tienda de complementos (botón en el README).
