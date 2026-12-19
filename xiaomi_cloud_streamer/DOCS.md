# Xiaomi Cloud Streamer (unofficial)

**English** · [Español](#español) · Unofficial project, not affiliated with Xiaomi.

Live video of Xiaomi cameras **through the Xiaomi cloud** (P2P or relay, like the Xiaomi Home
app), even when the camera is on another network. The video is converted to **H.264 + AAC** so it
works like any other Home Assistant camera: dashboards, live view, recording…

## Why install it

Without this add-on the integration already provides **built-in** video, but exactly as the camera
sends it: H.265 without audio, which Firefox and many devices cannot play. The add-on:

- converts the video to **H.264 with AAC audio**, which plays in any browser, in the app, on
  Chromecast and on dashboards;
- runs in a separate process, so it does not load Home Assistant;
- can publish the cameras over RTSP for VLC or an NVR on your network.

## Requirements

- The **Xiaomi Cloud Camera** integration installed and set up (the add-on reuses its session;
  you do not have to enter your username or password again).
- Cameras using the **CS2** protocol (for example `isa.camera.hlc7`, Mi Camera 2K Magnetic Mount).

## How it works

1. On start it reads the integration accounts (read only, from `.storage/core.config_entries`)
   and lists your cameras, including the ones shared with you.
2. It creates two streams per camera in an internal go2rtc:
   - `rtsp://127.0.0.1:8655/<did>`: SD converted to H.264 + AAC.
   - `rtsp://127.0.0.1:8655/<did>_hd`: HD (2K) converted to H.264 + AAC.
   - `<did>_raw` and `<did>_hd_raw`: the original (H.265 + G.711), not converted.
3. It only connects to a camera **while someone is watching** and disconnects when they stop.

With the video source set to `auto` or `streamer`, the integration uses these URLs automatically.

## Options

| Option | Default | Description |
|---|---|---|
| Publish RTSP on the local network | No | Opens port 8655 to your network for VLC, an NVR, etc. It has no password: enable it only on a trusted network. |
| Hardware acceleration | No | Uses the GPU (VAAPI / V4L2) to convert to H.264, when available. |
| Log level | info | `debug` shows more go2rtc detail. |

## Notes

- **New cameras:** restart the add-on so they show up.
- **CPU:** converting H.265 to H.264 uses CPU, especially in HD (2K). On a Raspberry Pi use SD.
  If your browser already plays H.265, you can use the `_raw` streams by changing the
  integration's URL template to `rtsp://127.0.0.1:8655/{stream}_raw`.
- **First frame:** connecting through the Xiaomi relay takes a few seconds.
- **Ports:** RTSP 8655 and API 11984 (local only). They do not clash with Home Assistant's own
  go2rtc.
- **Privacy:** the add-on does not store credentials; it reads them from Home Assistant each
  time and never writes them to the logs. The video goes through Xiaomi's servers, just as with
  the app.

## Troubleshooting

- *"Could not read the integration"*: install and set up the Xiaomi Cloud Camera integration
  first. If the session expired, log in again in the integration and restart the add-on.
- No video: check the add-on log. Connection errors say which step failed (servers, relay or
  camera).

---

## Español

Proyecto no oficial, sin relación con Xiaomi.

Vídeo en directo de las cámaras Xiaomi **a través de la nube de Xiaomi** (P2P o relay, como la
app Xiaomi Home), aunque la cámara esté en otra red. El vídeo se convierte a **H.264 + AAC** para
que funcione como cualquier cámara de Home Assistant: panel, vista en directo, grabación…

### Por qué instalarlo

Sin este complemento, la integración ya da el vídeo **integrado**, pero tal como sale de la
cámara: H.265 sin audio, que Firefox y muchos dispositivos no reproducen. El complemento:

- convierte el vídeo a **H.264 con audio AAC**, que se ve en cualquier navegador, en la app, en
  Chromecast y en los paneles;
- trabaja en un proceso aparte, así que no carga Home Assistant;
- puede publicar las cámaras por RTSP para VLC u otro NVR de tu red.

### Requisitos

- La integración **Xiaomi Cloud Camera** instalada y configurada (el complemento usa su sesión;
  no tienes que volver a poner usuario ni contraseña).
- Cámaras con protocolo **CS2** (por ejemplo `isa.camera.hlc7`, Mi Camera 2K Magnetic Mount).

### Cómo funciona

1. Al arrancar, lee las cuentas de la integración (solo lectura, desde
   `.storage/core.config_entries`) y lista tus cámaras, también las compartidas contigo.
2. Crea dos flujos por cámara en un go2rtc interno:
   - `rtsp://127.0.0.1:8655/<did>`: SD convertido a H.264 + AAC.
   - `rtsp://127.0.0.1:8655/<did>_hd`: HD (2K) convertido a H.264 + AAC.
   - `<did>_raw` y `<did>_hd_raw`: el original (H.265 + G.711), sin convertir.
3. Solo se conecta a la cámara **mientras alguien lo está viendo**, y se desconecta al cerrar.

La integración, con la fuente de vídeo en `auto` o `streamer`, usa estas URL automáticamente.

### Opciones

| Opción | Por defecto | Descripción |
|---|---|---|
| Publicar RTSP en la red local | No | Abre el puerto 8655 a la red para VLC, NVR, etc. No tiene contraseña: actívalo solo en una red de confianza. |
| Aceleración por hardware | No | Usa la GPU (VAAPI / V4L2) para convertir a H.264, si existe. |
| Nivel de log | info | `debug` muestra más detalle de go2rtc. |

### Notas

- **Cámaras nuevas:** reinicia el complemento para que aparezcan.
- **CPU:** convertir H.265 a H.264 consume CPU, sobre todo en HD (2K). En una Raspberry Pi usa
  SD. Si tu navegador ya reproduce H.265, puedes usar los flujos `_raw` cambiando la plantilla
  de URL de la integración a `rtsp://127.0.0.1:8655/{stream}_raw`.
- **Primer fotograma:** conectar por el relay de Xiaomi tarda unos segundos.
- **Puertos:** RTSP 8655 y API 11984 (solo local). No choca con el go2rtc de Home Assistant.
- **Privacidad:** el complemento no guarda credenciales; las lee de Home Assistant cada vez y
  no las escribe en los logs. El vídeo pasa por los servidores de Xiaomi igual que con la app.

### Problemas

- *"No se pudo leer la integración"*: instala y configura antes la integración Xiaomi Cloud
  Camera. Si la sesión caducó, vuelve a iniciar sesión en la integración y reinicia el complemento.
- Sin vídeo: mira el log del complemento. Los errores de conexión indican en qué paso falló
  (servidores, relay o cámara).
