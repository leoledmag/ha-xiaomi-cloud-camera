# Cambios

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/).

Desde 2026.12.0 las versiones siguen el formato de Home Assistant: **año.mes.número**
(`2026.12.0`, `2026.12.1`, `2027.1.0`…). Las versiones `0.x` anteriores no se publicaron.

## [Sin publicar]

### Cambiado
- La documentación principal está en inglés (`README.md`); la versión en español pasa a
  `README.es.md`. La guía del complemento tiene primero el inglés y después el español.

## [2026.12.0] - 2026-12-10

### Añadido
- Vídeo en directo **integrado**, sin complemento: la integración conecta con la cámara por el
  P2P/relay de Xiaomi (CS2) y entrega el vídeo H.265 original (sin audio). Nueva fuente de vídeo
  `native`.
- La fuente `auto` usa el complemento si está en marcha, si no el vídeo integrado y, si la cámara no
  es CS2, la nube de Google/Alexa.
- Imagen fija desde el propio vídeo mientras se está viendo.
- Interfaz en 15 idiomas: inglés, español, alemán, francés, italiano, neerlandés, portugués
  (Portugal y Brasil), polaco, ruso, ucraniano, checo, sueco y chino (simplificado y tradicional).
- Las opciones explican qué aporta el complemento y cuándo conviene instalarlo.
- Logotipo propio con los colores de Xiaomi Home (carpeta `brand/`, Home Assistant 2026.3+) e
  iconos para las entidades.
- README en inglés.

### Cambiado
- Versiones con el formato de Home Assistant (año.mes.número).
- El nombre indica que la integración es **no oficial**: «Xiaomi Cloud Camera (unofficial)».

## 0.2.0 - 2026-12-10 (no publicada)

### Añadido
- Complemento **Xiaomi Cloud Streamer** para Home Assistant OS: vídeo remoto convertido a
  H.264 + AAC con go2rtc y ffmpeg.
- La cámara usa el complemento automáticamente cuando responde; imagen fija desde el complemento.

## 0.1.1 - 2026-12-09 (no publicada)

### Añadido
- Cámaras compartidas contigo por otras cuentas.

## 0.1.0 - 2026-12-08 (no publicada)

### Añadido
- Primera versión: inicio de sesión con captcha y verificación en dos pasos, entidades desde la
  especificación MIoT, miniatura del último evento y stream experimental de Google/Alexa.

[2026.12.0]: https://github.com/leoledmag/ha-xiaomi-cloud-camera/releases/tag/2026.12.0
