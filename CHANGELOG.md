# Cambios

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/); versiones
[SemVer](https://semver.org/lang/es/).

## [0.3.0] - 2026-12-10

### Añadido
- Vídeo en directo **integrado**, sin complemento: la integración conecta con la cámara por el
  P2P/relay de Xiaomi (CS2) y entrega el vídeo H.265 original (sin audio). Nueva fuente de vídeo
  `native`.
- La fuente `auto` usa el complemento si está en marcha, si no el vídeo integrado y, si la cámara no
  es CS2, la nube de Google/Alexa.
- Imagen fija desde el propio vídeo mientras se está viendo.
- Logotipo propio (carpeta `brand/`, Home Assistant 2026.3+) e iconos para las entidades.

## [0.2.0] - 2026-12-10

### Añadido
- Complemento **Xiaomi Cloud Streamer** para Home Assistant OS: vídeo remoto convertido a
  H.264 + AAC con go2rtc y ffmpeg.
- La cámara usa el complemento automáticamente cuando responde; imagen fija desde el complemento.

## [0.1.1] - 2026-12-09

### Añadido
- Cámaras compartidas contigo por otras cuentas.

## [0.1.0] - 2026-12-08

### Añadido
- Primera versión: inicio de sesión con captcha y verificación en dos pasos, entidades desde la
  especificación MIoT, miniatura del último evento y stream experimental de Google/Alexa.

[0.3.0]: https://github.com/leoledmag/ha-xiaomi-cloud-camera/releases/tag/v0.3.0
