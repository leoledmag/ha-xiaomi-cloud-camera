# Xiaomi Cloud Streamer (no oficial / unofficial)

*[English below](#english)* · Proyecto no oficial, sin relación con Xiaomi.

Vídeo en directo de las cámaras Xiaomi **a través de la nube de Xiaomi** (P2P o relay, como la
app Xiaomi Home), aunque la cámara esté en otra red. El vídeo se convierte a **H.264 + AAC** para
que funcione como cualquier cámara de Home Assistant: panel, vista en directo, grabación…

## Por qué instalarlo

Sin este complemento, la integración ya da el vídeo **integrado**, pero tal como sale de la
cámara: H.265 sin audio, que Firefox y muchos dispositivos no reproducen. El complemento:

- convierte el vídeo a **H.264 con audio AAC**, que se ve en cualquier navegador, en la app, en
  Chromecast y en los paneles;
- trabaja en un proceso aparte, así que no carga Home Assistant;
- puede publicar las cámaras por RTSP para VLC u otro NVR de tu red.

## Requisitos

- La integración **Xiaomi Cloud Camera** instalada y configurada (el complemento usa su sesión;
  no tienes que volver a poner usuario ni contraseña).
- Cámaras con protocolo **CS2** (por ejemplo `isa.camera.hlc7`, Mi Camera 2K Magnetic Mount).

## Cómo funciona

1. Al arrancar, lee las cuentas de la integración (solo lectura, desde
   `.storage/core.config_entries`) y lista tus cámaras, también las compartidas contigo.
2. Crea dos flujos por cámara en un go2rtc interno:
   - `rtsp://127.0.0.1:8655/<did>`: SD convertido a H.264 + AAC.
   - `rtsp://127.0.0.1:8655/<did>_hd`: HD (2K) convertido a H.264 + AAC.
   - `<did>_raw` y `<did>_hd_raw`: el original (H.265 + G.711), sin convertir.
3. Solo se conecta a la cámara **mientras alguien lo está viendo**, y se desconecta al cerrar.

La integración, con la fuente de vídeo en `auto` o `streamer`, usa estas URL automáticamente.

## Opciones

| Opción | Por defecto | Descripción |
|---|---|---|
| Publicar RTSP en la red local | No | Abre el puerto 8655 a la red para VLC, NVR, etc. No tiene contraseña: actívalo solo en una red de confianza. |
| Aceleración por hardware | No | Usa la GPU (VAAPI / V4L2) para convertir a H.264, si existe. |
| Nivel de log | info | `debug` muestra más detalle de go2rtc. |

## Notas

- **Cámaras nuevas:** reinicia el complemento para que aparezcan.
- **CPU:** convertir H.265 a H.264 consume CPU, sobre todo en HD (2K). En una Raspberry Pi usa
  SD. Si tu navegador ya reproduce H.265, puedes usar los flujos `_raw` cambiando la plantilla
  de URL de la integración a `rtsp://127.0.0.1:8655/{stream}_raw`.
- **Primer fotograma:** conectar por el relay de Xiaomi tarda unos segundos.
- **Puertos:** RTSP 8655 y API 11984 (solo local). No choca con el go2rtc de Home Assistant.
- **Privacidad:** el complemento no guarda credenciales; las lee de Home Assistant cada vez y
  no las escribe en los logs. El vídeo pasa por los servidores de Xiaomi igual que con la app.

## Problemas

- *"No se pudo leer la integración"*: instala y configura antes la integración Xiaomi Cloud
  Camera. Si la sesión caducó, vuelve a iniciar sesión en la integración y reinicia el complemento.
- Sin vídeo: mira el log del complemento. Los errores de conexión indican en qué paso falló
  (servidores, relay o cámara).

---

## English

Unofficial project, not affiliated with Xiaomi.

Live video of Xiaomi cameras **through the Xiaomi cloud** (P2P or relay, like the Xiaomi Home
app), even when the camera is on another network, converted to **H.264 + AAC** so it behaves like
any other Home Assistant camera.

**Why install it:** without the add-on the integration already provides the built-in video, but
as the camera sends it: H.265 without audio, which Firefox and many devices cannot play. The
add-on converts it to H.264 with AAC audio (plays everywhere: browsers, app, Chromecast,
dashboards), runs in a separate process so it does not load Home Assistant, and can publish the
cameras over RTSP for VLC or an NVR.

**Requirements:** the **Xiaomi Cloud Camera** integration installed and set up (the add-on
reuses its session) and cameras using the **CS2** protocol (e.g. `isa.camera.hlc7`).

**How it works:** on start it reads the integration accounts (read only, from
`.storage/core.config_entries`), lists your cameras (also shared ones) and creates two streams
per camera in an internal go2rtc: `rtsp://127.0.0.1:8655/<did>` (SD) and `/<did>_hd` (HD), both
H.264 + AAC, plus the original `<did>_raw` / `<did>_hd_raw`. It only connects to a camera while
someone is watching. With the video source set to `auto` or `streamer`, the integration uses
these URLs automatically.

**Options:** *Publish RTSP on the local network* (port 8655, no password: trusted networks only),
*Hardware acceleration* (VAAPI / V4L2 when available), *Log level*.

**Notes:** restart the add-on after adding cameras. HD (2K) conversion needs quite a lot of CPU;
on a Raspberry Pi use SD. Ports: RTSP 8655 and API 11984 (local only), they do not clash with
Home Assistant's own go2rtc. The add-on does not store credentials and masks them in the logs.
