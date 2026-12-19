> **Nota:** este es el informe de viabilidad original de la fase 0 (10/12/2026). Se conserva como
> referencia histórica y **no refleja el estado actual** del proyecto. Para el protocolo CS2 y lo que
> está implementado y verificado, consulta [`docs/cs2-protocol.md`](cs2-protocol.md).

# Fase 0: viabilidad del streaming remoto de cámaras Xiaomi

Fecha: 2026-12-10. Cámara objetivo: `isa.camera.hlc7` (Mi Camera 2K Magnetic Mount), firmware 4.5.6_0280.

> Leyenda: **[verificado]** = lo he visto en los binarios o en el código; **[inferido]** = deducción
> razonable que falta confirmar con la cámara real; **[externo]** = sale de terceros y está enlazado.

## 0. Material analizado

| Material | Detalle |
|---|---|
| Xiaomi Home oficial | `com.xiaomi.smarthome` 11.10.701 (arm64-v8a), 82 DEX y 134 `.so` |
| Versión "vevs" | `MiHome-v10-9-708.apk`, 11 DEX, librerías arm64 y armv7 |
| go2rtc | `AlexxIT/go2rtc` master, `internal/xiaomi` + `pkg/xiaomi` (MIT) |
| hass-xiaomi-miot | `al-one/hass-xiaomi-miot` (Apache-2.0) |
| Xiaomi-cloud-tokens-extractor | `PiotrMachowski/...` (MIT) |
| Análisis del protocolo PPPP/CS2 | W. Palant, [visión general](https://palant.info/2025/11/05/an-overview-of-the-pppp-protocol-for-iot-cameras/) y [cifrado](https://palant.info/2026/01/05/analysis-of-pppp-encryption/) |

Descompilación: jadx 1.5.1 sobre los DEX relevantes (`classes4/5/6/15/39/78.dex`). Las librerías
nativas se han analizado con `nm`/`readelf`/`strings`; todavía no las he desensamblado.

**Licencias:** las tres son compatibles con una integración bajo **Apache-2.0**. MIT (go2rtc y el
extractor) obliga a conservar el aviso de copyright, y Apache-2.0 (hass-xiaomi-miot) a conservar
el aviso y el `NOTICE` e indicar los cambios. Propongo publicar el repo con licencia Apache-2.0 y
un `NOTICE` con las atribuciones. **No** se redistribuirá ningún binario ni código de Xiaomi, CS2,
ThroughTek ni Agora.

## 1. Cómo obtiene el vídeo la app cuando el móvil no está en la red de la cámara

### 1.1 Dónde está el reproductor

- La ficha del modelo (`assets/device_config/plugin_config_*`, `pd_id` 71195) indica que la UI de
  `isa.camera.hlc7` es un **plugin React Native** que la app descarga aparte. **[verificado]**
  No viene dentro del APK. Para bajarlo hace falta la API de plugins con sesión iniciada, así que
  **no lo he obtenido**.
- Ese plugin no implementa el transporte. Llama al SDK nativo de cámaras de la app:
  `com.xiaomi.mistream.MIStream` / `XmStreamClient`, con comandos `MISS_CMD_*` y `RTC_IPCAM_*`.
  **[verificado]** Por tanto, el plugin JS no cambia nada del análisis de red.
- `MIStream` es un envoltorio JNI de **`libmiss.so`**. Métodos nativos **[verificado]**:
  `missClientSessionOpen`, `missClientSessionLanOpen`, `missCmdSend`, `missRdtSend`,
  `missRpcProcess`, `missSendAudioData`, `missSendVideoData`, `missClientSessionClose`, etc.

### 1.2 Librerías nativas implicadas

| Librería | Qué es | Exportaciones relevantes |
|---|---|---|
| `libmiss.so` | SDK "MISS" de Xiaomi: sesión, claves y elección de proveedor P2P | `Java_com_xiaomi_mistream_MIStream_*`, `miss_client_get_vendor`, `miss_json_get_vendor_params`, `cs2_client_init`, `tutk_client_init`, `mtp_client_connect`, KCP (`mtp_ikcp_*`), AES |
| `libPPCS_API.so` | CS2 Network PPCS (P2P "PPPP") | `PPCS_Initialize`, `PPCS_ConnectByServer`, `PPCS_Read/Write/Check/Close`, `PPCS_NetworkDetectByServer`. **Conserva los símbolos C++ internos** (ver 1.3) |
| `libmiio_PPPP_API.so` | Variante PPPP antigua (Yi/legacy) | `PPPP_Connect*`, `PPPP_WakeUp*`, `P2PServerMap` |
| `libIOTCAPIs.so`, `libAVAPIs.so`, `libRDTAPIs.so`, `libTUTKGlobalAPIs.so` | ThroughTek Kalay (TUTK) | `IOTC_Connect_ByUID_Parallel`, `avClientStartEx`, `RDT_*`, `AddUDPRelayConnectTask` |
| `libagora-rtc-sdk.so` | Agora RTSA (SDK de RTC en la nube) | `agora_rtc_join_channel`, `agora_rtc_send_video_data`, ... |
| `libsodiumjni.so` | libsodium | Intercambio de claves (`crypto_box_*`), ya reimplementado en go2rtc |

`libmiss.so` enlaza `libPPCS_API`, `libIOTCAPIs`, `libAVAPIs`, `libRDTAPIs`, `libTUTKGlobalAPIs`
y `libagora-rtc-sdk` (`NEEDED`). **[verificado]** El APK "vevs" (10.9.708) lleva las mismas piezas:
`libmiss.so` con MTP y CS2, pero sin Agora ("Can't support AGORA vendor"). No aporta nada nuevo
para el streaming.

### 1.3 Secuencia de conexión remota (CS2, la que usa `hlc7`)

1. **Petición a la nube.** `libmiss` genera un par de claves (libsodium) y pide a la app que
   llame a `POST /v2/device/miss_get_vendor` con `app_pubkey`, `did` y `support_vendors`. La
   llamada pasa por la callback Java `onMissRpcSend` → `sendCloudRequest`, firmada con
   `ssecurity` como el resto de la API MiIO. **[verificado]**
2. **Respuesta.** Trae `public_key` (de la cámara), `sign`, `vendor.vendor` (1=TUTK, 3=Agora,
   4=CS2, 6=MTP) y `vendor.vendor_params`. `MIStream` lee de ahí `p2p_id`, `init_string` y
   `expires`. `libmiss` además lee `license` y `crc_key`. El log nativo lo dice tal cual:
   `"init %d, server:%p, p2p_id:%s, license:%s, crc_key:%s"` y
   `"CS2: server\did\license\crckey\initstring empty."` **[verificado]**
3. **P2P.** `libmiss` llama a `PPCS_Initialize(init_string)` y
   `PPCS_ConnectByServer(p2p_id, modo, puerto, init_string)`. **[verificado]** Dentro de
   `libPPCS_API` el flujo es el CS2 clásico **[verificado por nombres de símbolos; detalle en
   el apartado externo]**:
   - `Hello` / `HelloAck` contra los **servidores P2P de CS2** que van codificados en el
     `init_string` (UDP 32100, con TCP 443 como alternativa [externo]). Así el cliente conoce
     su IP pública y su tipo de NAT.
   - `P2PReq` / `P2PReq_DSK` con el DID de la cámara. El servidor responde y envía `PunchTo`
     a ambos extremos.
   - `PunchPkt` / `P2PRdy`: **UDP hole punching** directo. También existe `SmartPunchTo`.
   - Si el punching falla: `ListReq`/`ListReqAck` (lista de relays, `"RlyNameList"`),
     `RlyHello`, `RlyPort`, `RlyReq`/`RlyReqAck`, `RlyTo`, `RlyPkt`, `RlyRdy`, es decir,
     **relay UDP por servidores de CS2**. Si eso también falla, **relay TCP**
     (`_TCPRelay_Proprietary_Encrypt`, `ERROR_PPCS_FAILED_TO_CONNECT_TCP_RELAY`). Existe un
     tercer modo, "device relay" (supernodos), y flags `SkipUDPRelay`/`SkipTCPRelay`/
     `SkipDeviceRelay`.
   - Una vez hay canal, `DRW`/`DRW_ACK` (datos fiables en 4 canales). **Esta capa es la misma
     que ya implementa go2rtc** en `pkg/xiaomi/miss/cs2`.
4. **Sesión MISS** sobre ese canal: `0x100` auth con `public_key` y `sign` → vídeo y audio
   cifrados con la clave compartida. **Esta capa también la tiene go2rtc.**

Los relays y los servidores P2P son **de CS2 Network** y van en el `init_string`. Xiaomi solo
expide las credenciales (`init_string`, `license`, `crc_key`, `expires`) por la nube.

### 1.4 Otros proveedores que soporta la app (no usados por `hlc7`)

- **TUTK/Kalay** (vendor 1): tiene P2P y relay propios (`AddUDPRelayConnectTask`,
  `IOTC_TCPRelayOnly_TurnOn`). go2rtc lo implementa en local y su propio README lo califica de
  poco fiable.
- **MTP** (vendor 6): transporte propio de Xiaomi ("mtp-sdk", KCP sobre UDP, señalización
  propia, STUN, relays propios y Agora). Banderas `LAN/WAN/WP/RELAY/AGORA/4G`. No está
  documentado públicamente y sería otro proyecto de ingeniería inversa entero.
- **Agora** (vendor 3): cámara y app se unen a un canal Agora (SFU en la nube). Depende del SDK
  propietario de Agora y de tokens de Xiaomi. No es reimplementable de forma razonable.

Qué vendor recibe una cámara lo decide la nube según lo que soporta su firmware. go2rtc pide
`support_vendors=TUTK_CS2_MTP` y documenta `hlc7` como **cs2+udp**.

## 2. Qué hace go2rtc y qué falta para pasar de local a remoto

| Capa | go2rtc | Para acceso remoto |
|---|---|---|
| Login Xiaomi (2FA y captcha) | ✅ `pkg/xiaomi/cloud.go` | Se reutiliza |
| `miss_get_vendor` y claves | ✅, pero **descarta** `init_string`, `license` y `crc_key` (solo guarda `p2p_id` para TUTK) | Guardar esos campos y su `expires` |
| Descubrimiento | Solo `LanSearch` (0x30) a `IP:32108` | **Nuevo:** decodificar el `init_string` (`PPPP_DecodeString`), `Hello` a los servidores, `P2PReq`(+DSK), punching, `P2PRdy` |
| Cifrado de señalización CS2 | Ninguno (en LAN no se usa) | **Nuevo:** "P2P_Proprietary_Encrypt", un XOR derivado de la clave tras `:`. Está publicado y roto [externo]. Revisar también el CRC/licencia (`crc_key`) |
| Relay | — | **Nuevo:** `ListReq` → `RlyHello` → `RlyPort` → `RlyReq` → `RlyPkt`/`RlyRdy`, y relay TCP como respaldo |
| DRW, canales y ACK | ✅ `pkg/xiaomi/miss/cs2/conn.go` | Se reutiliza; quizá haya que ajustar los timeouts a la latencia de Internet |
| Auth MISS y descifrado de medios | ✅ `pkg/xiaomi/miss`, `crypto` | Se reutiliza |
| hevc/pcma → RTSP/WebRTC | ✅ | Se reutiliza |

Lo que falta es **una sola capa**: el *rendezvous* CS2 por Internet (servidores, punching y
relay). Todo lo de encima ya existe y funciona con `hlc7`.

Dos cosas lo hacen abordable:
1. `libPPCS_API.so` **no está despojada de símbolos C++**: las funciones de cada mensaje y sus
   structs tienen nombre (`cs2p2p_PPPP_Proto_Write_P2PReqDSK(st_cs2p2p_P2PReqDSK*, ...)`,
   `..._RlyPortAck(...)`, etc.). Así es mucho más fácil sacar los formatos exactos.
2. Ya hay documentación pública de los tipos de mensaje, el `init_string` y el cifrado
   [externo]: [Palant](https://palant.info/2025/11/05/an-overview-of-the-pppp-protocol-for-iot-cameras/),
   [disector de Marrapese](https://github.com/pmarrapese/iot/tree/master/p2p/dissector),
   [magicus/pppp-dissector](https://github.com/magicus/pppp-dissector),
   [fbertone/lib32100](https://github.com/fbertone/lib32100) y
   [Elastic: cliente PPPP](https://www.elastic.co/security-labs/storm-on-the-horizon#building-a-p2p-client).
   Lo que **no** está documentado públicamente es la variante con **DSK y licencia** de PPCS 4/5
   ni el detalle del **relay**: Palant reconoce que no llegó a observarlo.

Hay que obtener de `libPPCS_API` dos cosas por análisis estático, documentándolas como hechos de
interoperabilidad: la tabla de `PPPP_DecodeString` y los formatos DSK/relay. No se copia código.
Lo ideal es validarlo con **capturas de tráfico reales** de la app de la cámara por datos móviles
(ver riesgos).

Alternativas descartadas:
- **Ejecutar las `.so` de Xiaomi/CS2** con un shim Bionic o un contenedor Android (redroid).
  Son binarios ARM de Android, no se pueden redistribuir, serían frágiles y en HA OS x86 harían
  falta emulación y un Android completo. Como mucho, un experimento de "trae tu propia librería",
  y no lo propongo.
- **Exponer la red de la tienda con una VPN** (WireGuard/Tailscale en un equipo de la tienda),
  usando go2rtc tal cual. **No es lo que pides**, pero es la alternativa más robusta si el
  remoto CS2 resultara inestable. La documentaré como plan B.

## 3. ¿Hay vídeo en directo servido por la nube (HLS/FLV) sin P2P?

**Corrección:** la versión anterior de este informe decía que no había ninguna vía en la nube. No es
del todo así.

**La app no tiene ningún endpoint de vídeo en directo por HTTP.** **[verificado]** He buscado en las
cadenas de los 82 DEX y en `libmiss`; lo único "live" es del módulo de directos de compras de
Youpin. El directo de la app siempre va por `miss` (CS2, TUTK, MTP o Agora).

**Pero la especificación MIoT de `hlc7` sí declara streams en la nube para los asistentes de voz**
**[verificado en la especificación]**:
- siid 8 `camera-stream-for-amazon-alexa`: acción 1 `start-rtsp-stream` (entrada piid 2
  `video-attribute`, salida piid 6 `stream-address`; caducidad en piid 8).
- siid 9 `camera-stream-for-google-home`: acción 1 `start-hls-stream` (entrada piid 2, salida
  piid 5).

hass-xiaomi-miot ya intenta estas acciones y, según el usuario, con esta cámara no da vídeo.
**[sin verificar]** No sabemos aún si:
- la nube rechaza la acción para cuentas sin la integración de Alexa o Google vinculada,
- la URL devuelta solo es accesible desde la nube de Amazon o Google, o
- el firmware no la implementa.

La fase 1 las prueba igualmente (modo `cloud`) y guarda el error en el atributo `stream_error`. Con
ese dato decidiremos si sirve como alternativa al P2P.

**Sí para grabaciones**, como alternativa o fallback **[verificado]** (app, y lo usa hass-xiaomi-miot):
- `business.smartcamera.api.io.mi.com`: `common/app/get/eventlist`, `common/app/get/fileIdEvents`,
  `miot/camera/app/v1/alarm/playlist/limit`, `common/app/get/cloudlist`, `common/app/m3u8`
  (HLS cifrado con AES-128; la clave se pide por URL firmada).
- `processor.smartcamera.api.io.mi.com`: `miot/camera/app/v1/img` (miniatura del evento) y
  `miot/camera/app/v1/mp4`.

Los clips de eventos (unos 10 s, normalmente gratis durante unos días; más con suscripción
"Cloud") se pueden listar y descargar. Así podremos mostrar **el último evento y su miniatura**.
No es vídeo en directo y llega con retraso.

## 4. Conclusión

### Fase 1 (login, cámaras y controles): **VIABLE**
Es la misma API que ya usan hass-xiaomi-miot y go2rtc: login con 2FA y captcha, lista de
dispositivos, `miotspec/prop/get|set` y la especificación de `home.miot-spec.com`. Esfuerzo:
**1–2 semanas** con tests y CI.

### Fase 2 (vídeo remoto por P2P o relay): **VIABLE CON LIMITACIONES**
- La arquitectura de la app está clara. Las credenciales P2P se obtienen con tu cuenta usando la
  misma llamada que ya hace go2rtc. Solo falta reimplementar en Go el rendezvous CS2: servidores,
  punching y relay.
- **No lo he podido validar contra tu cámara** porque desde aquí no hay cuenta ni cámara. Mientras
  no se pruebe, es una hipótesis técnica bien fundada, no un hecho.
- Esfuerzo estimado (servicio Go como fork o módulo de go2rtc, add-on de HA e imagen Docker):
  - Hole punching UDP, que cubre la mayoría de NAT domésticos: **2–3 semanas**.
  - Relay UDP y TCP por servidores CS2, para NAT simétrico o CGNAT: **+2–3 semanas**. Es la
    parte con más incertidumbre.
  - Integración en HA (cámara, fallback LAN, último evento y calidad hd/sd/auto): **1 semana**.
  - Cada paso necesita **iteraciones contigo**, con pruebas contra la cámara de la tienda.

### Riesgos
1. **DSK y licencia de PPCS 4.x/5.x**: si la nube de CS2 valida firmas que no consigamos
   reproducir, el remoto no funcionará. Mitigación: análisis de `libPPCS_API` (tiene símbolos)
   y capturas.
2. **Relay sin documentar**: requiere capturas reales. Tendrás que capturar con PCAPdroid en el
   móvil, por datos móviles, mientras ves la cámara en la app. Los pcap nunca se suben al repo.
3. **Firmware y nube**: una actualización puede cambiar el vendor (por ejemplo a MTP) o el
   protocolo, sin aviso. Hay que fijar la versión de firmware probada y detectar el vendor.
4. **Cuenta**: llamadas de login o de `miss_get_vendor` muy frecuentes pueden provocar captchas
   o bloqueos temporales. Mitigación: cachear el token y reutilizar las credenciales P2P hasta
   su `expires`.
5. **Legales y de términos de servicio**: es ingeniería inversa para interoperabilidad con tu
   propio dispositivo (en la UE la ampara el art. 6 de la Directiva 2009/24/CE), pero va contra
   los términos de Xiaomi y de CS2. No se redistribuyen binarios ni secretos de terceros.
6. **Rendimiento**: el relay de CS2 puede limitar el ancho de banda, así que el 2K en HEVC puede
   no ir fluido por relay. Por eso `subtype=sd` por defecto en remoto.
7. **Navegadores**: `hlc7` emite HEVC, y WebRTC en el navegador necesita H.264 o un navegador con
   HEVC. Para verlo en todos los clientes habrá que transcodificar (ffmpeg en go2rtc), con el
   coste de CPU que supone.

### Siguiente paso propuesto
Con tu confirmación: **fase 1** completa y, en paralelo, una **prueba de concepto mínima de
fase 2**: un comando Go que obtenga las credenciales con tu cuenta, decodifique el `init_string`,
haga `Hello` y `P2PReq` y nos diga si el punching hacia la cámara de la tienda tiene éxito. Ese
resultado decide si seguimos con la integración de vídeo remoto o pasamos al plan B (VPN y
go2rtc en local).
