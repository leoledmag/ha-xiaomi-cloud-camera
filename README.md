<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.png">
    <img src="assets/logo.png" alt="Xiaomi Cloud Camera (no oficial)" width="420">
  </picture>
</p>

<p align="center"><b>Español</b> · <a href="README.en.md">English</a></p>

<h1 align="center">Xiaomi Cloud Camera para Home Assistant</h1>

<p align="center">
  <a href="https://github.com/hacs/integration"><img src="https://img.shields.io/badge/HACS-Custom-41BDF5.svg" alt="HACS"></a>
  <a href="https://github.com/leoledmag/ha-xiaomi-cloud-camera/releases"><img src="https://img.shields.io/github/v/release/leoledmag/ha-xiaomi-cloud-camera" alt="Versión"></a>
  <a href="https://github.com/leoledmag/ha-xiaomi-cloud-camera/actions/workflows/validate.yml"><img src="https://github.com/leoledmag/ha-xiaomi-cloud-camera/actions/workflows/validate.yml/badge.svg" alt="Validación"></a>
  <a href="https://github.com/leoledmag/ha-xiaomi-cloud-camera/actions/workflows/tests.yml"><img src="https://github.com/leoledmag/ha-xiaomi-cloud-camera/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/leoledmag/ha-xiaomi-cloud-camera" alt="Licencia"></a>
</p>

Cámaras Xiaomi / Mi Home en Home Assistant **a través de la nube de Xiaomi**, como en la app:
controles, estado y **vídeo en directo remoto**, aunque la cámara esté en otra red.

> [!WARNING]
> **Proyecto no oficial.** No está afiliado, autorizado ni respaldado por Xiaomi. Úsalo solo con
> tus propios dispositivos y tu propia cuenta. Xiaomi puede cambiar su API sin aviso.

Interfaz disponible en 15 idiomas: español, inglés, alemán, francés, italiano, neerlandés,
portugués (Portugal y Brasil), polaco, ruso, ucraniano, checo, sueco y chino (simplificado y
tradicional).

## Contenido

- [Qué hace](#qué-hace)
- [Instalación](#instalación)
- [Configuración](#configuración)
- [Vídeo en directo](#vídeo-en-directo)
- [Modelos probados](#modelos-probados)
- [Limitaciones](#limitaciones)
- [Problemas frecuentes](#problemas-frecuentes)
- [Privacidad y seguridad](#privacidad-y-seguridad)
- [Desarrollo](#desarrollo)
- [Créditos y licencia](#créditos-y-licencia)

## Qué hace

| Función | Estado |
|---|---|
| Inicio de sesión desde la interfaz (usuario y contraseña, región) | ✅ |
| Captcha y verificación en dos pasos (SMS o correo) | ✅ |
| Renovación automática de la sesión; si caduca, pide la contraseña | ✅ |
| Cámaras propias **y compartidas contigo** | ✅ |
| Un dispositivo por cámara (modelo, firmware, estado en la nube) | ✅ |
| Entidades generadas desde la especificación MIoT del modelo | ✅ interruptores, selectores, números, textos, sensores, botones |
| Vídeo en directo remoto (P2P/relay de Xiaomi) **sin complemento** | ✅ H.265 original, sin audio |
| Vídeo en directo remoto con el complemento **Xiaomi Cloud Streamer** | ✅ H.264 + AAC, se ve en cualquier navegador |
| Imagen fija | ✅ del vídeo en directo, o miniatura del último evento de movimiento |
| Stream en la nube de Google Home / Alexa | ⚠️ Experimental: solo si Xiaomi lo permite para tu cuenta y modelo |
| Diagnósticos descargables (sin tokens ni datos personales) | ✅ |

Ejemplo de entidades de la **Mi Camera 2K Magnetic Mount** (`isa.camera.hlc7`): encendido,
visión nocturna (Off/On/Auto), marca de agua de hora, modo de grabación, rotación de imagen, luz
indicadora, detección de movimiento, intervalo de alarma, sensibilidad, horario de detección,
estado y espacio de la tarjeta SD.

## Instalación

Requisitos: Home Assistant **2025.1** o posterior (el logotipo de la integración se muestra desde
la 2026.3).

### HACS (recomendado)

[![Abrir en HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=leoledmag&repository=ha-xiaomi-cloud-camera&category=integration)

1. Pulsa el botón de arriba, o en HACS → ⋮ → *Repositorios personalizados* añade
   `https://github.com/leoledmag/ha-xiaomi-cloud-camera` con la categoría **Integración**.
2. Instala **Xiaomi Cloud Camera** y reinicia Home Assistant.

### Manual

1. Descarga `xiaomi_cloud_camera.zip` de la [última versión](https://github.com/leoledmag/ha-xiaomi-cloud-camera/releases/latest).
2. Descomprímelo en `config/custom_components/xiaomi_cloud_camera/`.
3. Reinicia Home Assistant.

## Configuración

[![Añadir integración](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=xiaomi_cloud_camera)

1. *Ajustes → Dispositivos y servicios → Añadir integración → Xiaomi Cloud Camera*.
2. Introduce tu correo, teléfono o ID de Xiaomi, la contraseña y la **región del servidor** (la
   misma que en la app Xiaomi Home: `de` para Europa, `cn` para China, etc.).
3. Si Xiaomi lo pide, resuelve el captcha y/o introduce el código que te llegue por SMS o correo.

**La contraseña no se guarda.** Solo se guardan los tokens de sesión en el almacenamiento de
Home Assistant. En los logs los identificadores aparecen enmascarados.

### Opciones

*Ajustes → Dispositivos y servicios → Xiaomi Cloud Camera → Configurar*.

| Opción | Por defecto | Descripción |
|---|---|---|
| Intervalo de sondeo | 60 s | Cada cuánto se leen las propiedades (una petición para todas las cámaras). Valores muy bajos pueden bloquear temporalmente la cuenta. |
| Fuente de vídeo | Automático | Ver [Vídeo en directo](#vídeo-en-directo). |
| Plantilla de URL del servicio de streaming | `rtsp://127.0.0.1:8655/{stream}` | Solo para el complemento. `{stream}` es el id de la cámara (SD) o el id seguido de `_hd` (HD). También `{did}`, `{model}`, `{quality}`. |
| Calidad | SD | `sd`, `hd` o `auto` (= HD). |

## Vídeo en directo

La integración se conecta a la cámara igual que la app Xiaomi Home: por **P2P** si se puede, o por
los **servidores relay de Xiaomi** si tu red no lo permite (por ejemplo, con NAT simétrico). Solo
se conecta mientras alguien está viendo la cámara.

| Fuente de vídeo | Qué necesita | Vídeo | Audio | Navegadores |
|---|---|---|---|---|
| **Automático** | — | El complemento si está en marcha; si no, el integrado; si la cámara no es compatible, la nube de Google/Alexa | | |
| **Integrado** (`native`) | Nada | H.265 original | ❌ | Safari, Chrome/Edge recientes, app de Home Assistant. **No Firefox.** |
| **Complemento** (`streamer`) | Home Assistant OS o Supervised | H.264 | ✅ AAC | Todos |
| **Nube** (`cloud`) | Que Xiaomi lo permita | Según Xiaomi | — | — |
| **Sin vídeo** (`none`) | — | Solo miniatura de eventos | | |

### ¿Por qué instalar el complemento?

El vídeo integrado funciona sin instalar nada más, pero entrega el vídeo tal como sale de la
cámara. El complemento **Xiaomi Cloud Streamer** mejora la experiencia:

| | Integrado | Con el complemento |
|---|---|---|
| Se ve en todos los navegadores (también Firefox) y en Chromecast, paneles, NVR… | ❌ solo con soporte H.265 | ✅ H.264 |
| Audio | ❌ | ✅ AAC |
| Carga en Home Assistant | La conexión con la cámara corre dentro de Home Assistant | En un proceso aparte (go2rtc + ffmpeg); si falla, no afecta a Home Assistant |
| Ver desde VLC u otro NVR de tu red | ❌ | ✅ opcional (RTSP) |
| Requisitos | Ninguno | Home Assistant OS o Supervised; más CPU para convertir (sobre todo en HD) |

**Por qué:** las cámaras Xiaomi envían H.265 y audio G.711, que la mayoría de navegadores no
reproducen. El complemento lo convierte a H.264 + AAC, el formato que entiende cualquier
reproductor. Con la fuente de vídeo en *Automático*, la integración lo usa en cuanto está en marcha.

### Complemento Xiaomi Cloud Streamer

[![Añadir repositorio de complementos](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fleoledmag%2Fha-xiaomi-cloud-camera)

1. Instala y configura primero la integración.
2. Pulsa el botón de arriba, o en *Ajustes → Complementos → Tienda de complementos → ⋮ →
   Repositorios* añade `https://github.com/leoledmag/ha-xiaomi-cloud-camera`.
3. Instala **Xiaomi Cloud Streamer** (la primera vez compila; tarda unos minutos) e inícialo.

Usa la sesión de la integración (no hay que volver a iniciar sesión) y convierte el vídeo a
H.264 + AAC. La conversión en HD (2K) necesita bastante CPU; en una Raspberry Pi usa SD. Más
detalles en [`xiaomi_cloud_streamer/DOCS.md`](xiaomi_cloud_streamer/DOCS.md).

## Modelos probados

| Modelo | Nombre | Firmware | Controles | Vídeo remoto |
|---|---|---|---|---|
| `isa.camera.hlc7` | Mi Camera 2K (Magnetic Mount) | 4.5.6_0280 | ✅ | ✅ por relay |

Cualquier cámara con especificación MIoT publicada debería generar sus entidades. El vídeo
remoto funciona con cámaras que usan el protocolo **CS2**. Si pruebas otro modelo,
[cuéntanos el resultado](https://github.com/leoledmag/ha-xiaomi-cloud-camera/issues/new?template=modelo.yml).

## Limitaciones

- **Solo protocolo CS2** para el vídeo remoto. Las cámaras que usan otros protocolos de Xiaomi
  (TUTK, Agora, MTP) no tienen vídeo todavía; el atributo `stream_error` lo indica.
- El vídeo integrado no tiene audio ni conversión: si tu navegador no reproduce H.265, usa el
  complemento.
- No se exponen acciones destructivas (como formatear la tarjeta SD). Los botones de funciones
  del fabricante están desactivados por defecto.
- Las cámaras nuevas aparecen al recargar la integración (y al reiniciar el complemento).
- Una región por entrada: si tienes dispositivos en varias regiones, añade la integración una vez
  por región.

## Problemas frecuentes

<details>
<summary>No veo el vídeo</summary>

Mira los atributos de la entidad cámara en *Herramientas para desarrolladores → Estados*:
`stream_origin` indica la fuente usada y `stream_error` el motivo del fallo. Con el vídeo
integrado, prueba en Chrome, Edge o Safari (Firefox no reproduce H.265) o instala el complemento.
</details>

<details>
<summary>«Se han enviado demasiados códigos» al iniciar sesión</summary>

Xiaomi limita los códigos de verificación por día. Espera unas horas y vuelve a intentarlo.
</details>

<details>
<summary>Faltan cámaras</summary>

Se listan las cámaras propias y las compartidas contigo en la región elegida. Comprueba que la
región coincide con la de la app y recarga la integración.
</details>

<details>
<summary>Cómo enviar un informe de error</summary>

Activa el registro de depuración en la integración, reproduce el problema y descarga los
diagnósticos. Abre una [issue](https://github.com/leoledmag/ha-xiaomi-cloud-camera/issues/new/choose)
con ellos. Revisa que no queden datos personales.
</details>

## Privacidad y seguridad

- Las peticiones van solo a servidores de Xiaomi (`account.xiaomi.com`, `*.api.io.mi.com`,
  servidores CS2 y relay) y a `miot-spec.org` (especificaciones públicas, sin datos tuyos).
- El vídeo integrado se sirve solo en `127.0.0.1`, con un puerto y un token aleatorios.
- No hay telemetría.
- Para avisar de un problema de seguridad, sigue [`SECURITY.md`](SECURITY.md).

## Desarrollo

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
pytest -q
ruff check . && ruff format --check .
```

El servicio del complemento está en Go, en [`streamer/`](streamer/README.md). El protocolo está
documentado en [`docs/cs2-protocol.md`](docs/cs2-protocol.md). Lee [`CONTRIBUTING.md`](CONTRIBUTING.md)
antes de enviar cambios.

## Créditos y licencia

Licencia **Apache 2.0**. Basado en el trabajo de
[go2rtc](https://github.com/AlexxIT/go2rtc) (MIT),
[hass-xiaomi-miot](https://github.com/al-one/hass-xiaomi-miot) (Apache 2.0) y
[Xiaomi-cloud-tokens-extractor](https://github.com/PiotrMachowski/Xiaomi-cloud-tokens-extractor) (MIT).
Atribuciones completas en [`NOTICE`](NOTICE). "Xiaomi", "Mi Home" y "Home Assistant" son
marcas de sus propietarios. El logotipo de este proyecto es original: se inspira en los colores
de Xiaomi Home, pero no usa los logotipos de Xiaomi ni de Home Assistant.
