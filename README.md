# Xiaomi Cloud Camera para Home Assistant

> ⚠️ **Proyecto no oficial.** No está afiliado, autorizado ni respaldado por Xiaomi. Úsalo solo
> con tus propios dispositivos y tu propia cuenta. Xiaomi puede cambiar su API en cualquier
> momento y dejar de funcionar sin aviso.

Integración personalizada (instalable con HACS) para cámaras Xiaomi / Mi Home que funciona **a
través de la nube de Xiaomi**: no hace falta que Home Assistant esté en la misma red que la cámara.

## Qué hace

| Función | Estado |
|---|---|
| Inicio de sesión desde la interfaz (usuario y contraseña, región) | ✅ |
| Captcha y verificación en dos pasos (SMS o correo) | ✅ |
| Reautenticación cuando caduca la sesión | ✅ (renovación automática con `passToken`; si falla, pide la contraseña) |
| Un dispositivo por cámara (modelo, firmware, estado online) | ✅ |
| Entidades generadas desde la especificación MIoT del modelo | ✅ switch, select, number, text, sensor, binary_sensor, button |
| Miniatura del último evento de movimiento (nube) | ✅ |
| Vídeo en directo remoto por P2P/relay (como la app), H.264 + AAC | ✅ Con el complemento **Xiaomi Cloud Streamer** (Home Assistant OS / Supervised) |
| Vídeo en directo remoto sin complemento (H.265 original, sin audio) | ✅ Integrado; cualquier instalación. Necesita un navegador o app que reproduzca H.265 |
| Imagen fija en directo | ✅ Con el complemento (como mucho cada 5 min) |
| Vídeo en directo con el stream en la nube de Google Home / Alexa | ⚠️ Experimental: solo si Xiaomi lo permite para tu cuenta y modelo |

Ejemplos de entidades para la **Mi Camera 2K Magnetic Mount** (`isa.camera.hlc7`):
encendido de la cámara, visión nocturna (Off/On/Auto), marca de agua de hora, modo de grabación,
rotación de imagen, luz indicadora, detección de movimiento, intervalo de alarma, sensibilidad,
horario de detección, estado y espacio de la tarjeta SD, y botones de acciones del fabricante.

## Instalación

### HACS (recomendado)

1. HACS → menú ⋮ → *Repositorios personalizados*.
2. Añade `https://github.com/leoledmag/ha-xiaomi-cloud-camera`, categoría **Integración**.
3. Instala **Xiaomi Cloud Camera** y reinicia Home Assistant.

> HACS solo puede descargar repositorios **públicos**. Si el repositorio es privado, usa la
> instalación manual.

### Manual

1. Copia `custom_components/xiaomi_cloud_camera` en la carpeta `config/custom_components/` de tu
   Home Assistant.
2. Reinicia Home Assistant.

Requisitos: Home Assistant 2025.1 o posterior.

### Complemento de vídeo (Home Assistant OS)

Sin complemento, la integración ya da el vídeo **integrado**: conecta ella misma con la cámara
y entrega el vídeo original en **H.265, sin audio**. Se ve en Safari, en Chrome/Edge recientes y
en la app de Home Assistant; Firefox no reproduce H.265.

Para que se vea en cualquier navegador y con audio, instala el complemento. El vídeo lo da
entonces el complemento **Xiaomi Cloud Streamer**, que se conecta a la cámara
por la nube de Xiaomi (igual que la app) y lo convierte a H.264 + AAC para que se vea como
cualquier otra cámara de Home Assistant.

1. Instala y configura primero la integración (arriba).
2. *Ajustes → Complementos → Tienda de complementos → ⋮ → Repositorios*, añade
   `https://github.com/leoledmag/ha-xiaomi-cloud-camera`.
3. Instala **Xiaomi Cloud Streamer** (la primera vez compila; tarda unos minutos) e inícialo.
4. Listo: con la fuente de vídeo en `auto`, la cámara usa el complemento en cuanto responde.

Más detalles en [`xiaomi_cloud_streamer/DOCS.md`](xiaomi_cloud_streamer/DOCS.md).

## Configuración

1. *Ajustes → Dispositivos y servicios → Añadir integración → Xiaomi Cloud Camera*.
2. Introduce tu correo, teléfono o ID de Xiaomi, la contraseña y la **región del servidor**
   (la misma que tienes en la app Xiaomi Home: `de` para Europa, `cn` para China, etc.).
3. Si Xiaomi lo pide, resuelve el captcha y/o introduce el código que te llegue por SMS o correo.

**La contraseña no se guarda.** Solo se guardan los tokens de sesión (`passToken`,
`serviceToken`, `ssecurity`) en el almacenamiento de configuración de Home Assistant. En los logs
los identificadores aparecen enmascarados y los diagnósticos ocultan tokens, MAC e IPs.

### Opciones

| Opción | Por defecto | Descripción |
|---|---|---|
| Intervalo de sondeo | 60 s | Cada cuánto se leen las propiedades. Cada sondeo hace **una** petición para todas las cámaras; la lista de dispositivos se refresca cada 5 sondeos. Valores muy bajos pueden provocar bloqueos temporales de la cuenta. |
| Fuente de vídeo | Automático | `auto` (el complemento si responde; si no, el vídeo integrado; si la cámara no es CS2, la nube de Google/Alexa), `streamer` (complemento), `native` (integrado, H.265 sin audio), `cloud` o `none`. |
| Plantilla de URL del servicio de streaming | `rtsp://127.0.0.1:8655/{stream}` | `{stream}` es `<did>` (SD) o `<did>_hd` (HD). También `{did}`, `{model}`, `{quality}`. |
| Calidad | SD | `sd`, `hd` o `auto` (= HD). La HD (2K) necesita bastante CPU para la conversión. |

## Modelos probados

| Modelo | Nombre | Firmware | Controles | Vídeo remoto |
|---|---|---|---|---|
| `isa.camera.hlc7` | Mi Camera 2K (Magnetic Mount) | 4.5.6_0280 | ✅ | ✅ por relay (prueba con `xmcs2probe`); complemento pendiente de prueba real |

Cualquier cámara con especificación MIoT publicada debería generar sus entidades
automáticamente. Si pruebas otro modelo, abre una issue con el modelo y el resultado.

## Limitaciones conocidas

- **Vídeo en directo:** Xiaomi no ofrece un endpoint público de vídeo en directo para terceros.
  - Algunas especificaciones declaran un stream para Google Home / Alexa. La integración lo
    intenta, pero Xiaomi puede rechazarlo; en ese caso el atributo `stream_error` de la
    cámara indica el motivo. Otras integraciones han tenido el mismo problema.
  - El vídeo remoto "como la app" (P2P/relay de CS2) lo da el complemento o, sin él, la propia
    integración (H.265 sin audio). Solo para cámaras
    CS2 (como `isa.camera.hlc7`); otros protocolos de Xiaomi (TUTK, etc.) no están soportados.
    Detalles en [`docs/cs2-protocol.md`](docs/cs2-protocol.md).
- Sin complemento, la imagen fija es la del **último evento de movimiento guardado en la
  nube**, no una captura en directo.
- No se exponen acciones destructivas como formatear la tarjeta SD. Los botones de otras acciones
  están desactivados por defecto.
- Las cámaras nuevas que añadas a la cuenta aparecen al recargar la integración.
- Solo se soporta una región por entrada. Si tienes dispositivos en varias regiones, añade la
  integración una vez por región.

## Privacidad y seguridad

- Las peticiones van solo a servidores de Xiaomi (`account.xiaomi.com`, `*.api.io.mi.com`,
  `*.smartcamera.api.io.mi.com`) y a `miot-spec.org` (especificaciones públicas, sin datos tuyos).
- No hay telemetría.
- Si encuentras un problema de seguridad, no lo publiques en una issue: contacta con el autor.

## Desarrollo

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
pytest -q
ruff check . && ruff format --check .
```

## Créditos y licencia

Licencia **Apache 2.0**. Basado en el trabajo de
[go2rtc](https://github.com/AlexxIT/go2rtc) (MIT),
[hass-xiaomi-miot](https://github.com/al-one/hass-xiaomi-miot) (Apache 2.0) y
[Xiaomi-cloud-tokens-extractor](https://github.com/PiotrMachowski/Xiaomi-cloud-tokens-extractor) (MIT).
Atribuciones completas en [`NOTICE`](NOTICE).
