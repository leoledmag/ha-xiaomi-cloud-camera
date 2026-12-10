# Protocolo CS2 (PPPP/PPCS) para acceso remoto a cámaras Xiaomi

Notas técnicas de la prueba de concepto de la fase 2 (`streamer/`). Cada punto lleva su estado:

- **[binario]**: leído en `libPPCS_API.so` (arm64, app Xiaomi Home 11.10.701; los símbolos C++ no
  están eliminados).
- **[vector]**: comprobado con un vector de prueba público.
- **[test]**: comprobado solo contra nuestro simulador (coherencia interna, no contra Xiaomi).
- **[sin verificar]**: hipótesis pendiente de probar con una cámara real.

## 1. De dónde salen los parámetros

`POST /v2/device/miss_get_vendor` (API RC4 normal) con
`{"app_pubkey":"<hex>","did":"<did>","support_vendors":"TUTK_CS2_MTP"}`.

Respuesta: `vendor.vendor` (1 TUTK, 3 Agora, 4 CS2, 6 MTP), `vendor.vendor_params` (`p2p_id`,
`init_string`, `expires`, `license`, `crc_key`), `public_key` y `sign` de la cámara. **[binario]**

go2rtc solo usa `p2p_id` (TUTK) y las claves, porque en LAN no hace falta más. Para el acceso
remoto hacen falta `p2p_id` (el DID de CS2) y `init_string`. En el cliente, `license` y `crc_key`
no aparecen en la llamada de conexión, así que parecen ser datos para el lado de la cámara.
**[binario]**

## 2. Cómo conecta la librería

`cs2_client_connect`:

1. `PPCS_Initialize({"InitString":"…","SessAliveSec":…,"MaxNumSess":…,"APILogFile":"…"})`.
2. `PPCS_ConnectByServer(did, 0x7A, puerto, servidor)` con:
   - remoto: `{"InitString":"…", "AllowRP2P":1, "NoWaitOffLine":1}`;
   - IP conocida: `{"InitString":"…", "AllowRP2P":1, "SkipP2P":1, "SkipTCPRelay":1,
     "SkipUDPRelay":1, "0x7X_Timeout":30, "SpecificIP":"…"}`.

**[binario]**

## 3. Init string

Formato `TEXTO:CLAVE`. `TEXTO` se decodifica con `PPPP_DecodeString`:

- dos letras por byte: `c = ((s[2i] << 4) + s[2i+1] + 0xAF) & 0xFF`;
- `x = 0x39 XOR` todos los bytes ya decodificados;
- `out[i] = T[i % 54] ^ x ^ c`, con la tabla de 54 bytes en el offset `0x109fd`.

El resultado es la lista de IPs de los servidores separadas por comas (puerto UDP 32100).
`CLAVE` es la clave del cifrado de paquetes. **[binario] [vector]**

## 4. Cifrado de paquetes (`P2P_Proprietary_Encrypt`)

- La clave son como mucho 20 caracteres. Se calcula `k[0]` = suma de los bytes, `k[1] = -suma`,
  `k[2]` = suma de `b/3` y `k[3]` = XOR de los bytes (todo módulo 256).
- `out[0] = T2[k[0]] ^ in[0]`.
- `out[i] = T2[(k[p & 3] + p) & 0xFF] ^ in[i]`, donde `p` es el byte **cifrado** anterior.
- Tabla `T2` de 256 bytes en el offset `0x10a73`. Con la clave vacía los datos no cambian.

**[binario] [test]**

No sabemos si las cámaras de Xiaomi cifran también los paquetes P2P directos. En LAN, go2rtc
funciona sin cifrar. **[sin verificar]** El cliente detecta el modo de cada paquete (si el primer
byte es `0xF1`, va en claro) y responde en el mismo modo. Mientras no lo sabe, envía las dos
versiones.

## 5. Mensajes

Cabecera: `F1 tipo longitud(BE16)`.

| Mensaje | Tipo | Contenido |
|---|---|---|
| HELLO | 0x00 | vacío |
| HELLO_ACK | 0x01 | dirección pública del cliente (16) |
| P2P_REQ | 0x20 | DID (20) + dirección local (16) |
| P2P_REQ_ACK | 0x21 | 4 bytes, ¿resultado? **[sin verificar]** |
| P2P_REQ_DSK | 0x26 | P2P_REQ + 1 + 3 bytes + DSK (24) |
| PUNCH_TO | 0x40 | dirección de la otra parte (16) |
| PUNCH_PKT | 0x41 | DID (20) |
| P2P_RDY | 0x42 | DID (20) |
| LST_REQ / LST_REQ_ACK | 0x67 / 0x69 | DID (20) / lista de relays (formato sin confirmar) |
| RLY_HELLO / ACK | 0x70 / 0x71 | |
| RLY_PORT / ACK | 0x72 / 0x73 | ACK: marca BE32 + puerto (8) |
| RLY_REQ / ACK | 0x80 / 0x81 | DID + dirección + BE32 (40) |
| RLY_TO | 0x82 | dirección + BE32 (20) |
| RLY_PKT | 0x83 | marca BE32, DID, rol (28) |
| RLY_RDY | 0x84 | DID (20) |
| DRW / DRW_ACK | 0xD0 / 0xD1 | datos (igual que en LAN, ver go2rtc) |
| ALIVE / ALIVE_ACK | 0xE0 / 0xE1 | vacío |
| CLOSE | 0xF0 | vacío |

**[binario]**

- **DID:** prefijo (8 bytes, máximo 7 caracteres), número (BE32) y código de comprobación
  (8 bytes).
- **Dirección:** familia `0x0002` (BE16), puerto (LE16), IPv4 con los bytes al revés y 8 ceros.
  Coincide con cómo lee go2rtc el `P2P_RDY_TCP` en LAN.

## 6. Flujo implementado (P2P por "hole punching")

1. El cliente envía `HELLO` a cada servidor cada segundo hasta recibir `HELLO_ACK`.
2. Envía `P2P_REQ` (con el DID de la cámara y su dirección local) a todos los servidores.
3. Los servidores responden `P2P_REQ_ACK` y `PUNCH_TO` con la dirección de la cámara. A la cámara
   le dan la nuestra.
4. Ambos lados se envían `PUNCH_PKT`. Quien recibe uno responde `P2P_RDY`.
5. Con `P2P_RDY` la sesión está lista y empieza la capa DRW: canales, ACK y MISS, igual que en
   LAN (código de go2rtc).

**[binario] [test]**. Contra los servidores reales: **[sin verificar]**.

## 6b. Primera prueba real (isa.camera.hlc7, 10/12/2026)

**[verificado con los servidores reales]**
- `miss_get_vendor` devuelve vendor 4 (CS2), un DID `XMSYDEA-…` y un `init_string` de 76
  caracteres **sin clave** (`:` vacío): el tráfico va **sin cifrar**.
- El decodificador da 3 servidores (Google Cloud, UDP 32100) y los tres responden a `HELLO`.
- `P2P_REQ` funciona tal cual (sin DSK): `P2P_REQ_ACK` con payload `00000000` y dos `PUNCH_TO`
  (dirección pública y dirección LAN de la cámara, el mismo puerto en ambas).
- La cámara no llega a contestar a los `PUNCH_PKT`. Cada servidor vio un puerto público distinto
  del cliente (NAT simétrico en la red del cliente), así que el hole punching no puede funcionar
  desde esa red: hace falta el relay.



- **Relay (`RLY_*`)**: no está implementado. Sin él, la conexión falla si las dos redes usan NAT
  simétrico (habitual en CGNAT o redes móviles). Las estructuras están arriba, pero sin una
  captura real no se puede validar el orden ni el contenido de `LST_REQ_ACK`.
- **DSK**: PPCS 4.x/5.x puede exigir `P2P_REQ_DSK` con una DSK que no aparece en el
  `init_string`. Si el servidor no contesta a `P2P_REQ`, este es el primer sospechoso.
- **Expiración**: `vendor_params.expires` indica cuánto dura el `init_string`. Hay que pedir uno
  nuevo antes de cada conexión.

## 8. Cómo probar

```bash
cd streamer && go build -o bin/xmcs2probe ./cmd/xmcs2probe
export XIAOMI_USER_ID=…        # id numérico de la cuenta
export XIAOMI_PASS_TOKEN=…     # passToken (ver streamer/README.md)
./bin/xmcs2probe -region de -did <did> -quality sd -out /tmp/test.h265 -v
```

Con `-v` la salida solo muestra tipos y tamaños de los mensajes, con el DID y las IPs públicas
enmascaradas. Se puede compartir para depurar.
