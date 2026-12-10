# streamer: prueba de concepto de vídeo remoto (fase 2)

Esto es una **prueba de concepto**, todavía no es el servicio final. `xmcs2probe`:

1. inicia sesión en la nube de Xiaomi con un `passToken`;
2. pide los parámetros P2P de la cámara (`miss_get_vendor`);
3. se conecta a ella **a través de los servidores CS2**, sin estar en su red;
4. arranca el vídeo (MISS) y guarda los primeros fotogramas en un archivo.

**Estado: sin probar contra una cámara real.** Los algoritmos salen del análisis de la librería
de la app oficial y están probados con tests y un simulador local. Aún no se ha visto funcionar
con los servidores de Xiaomi. El relay no está implementado. Detalles en
[`docs/cs2-protocol.md`](../docs/cs2-protocol.md).

## Uso

Requiere Go 1.26.

```bash
cd streamer
go build -o bin/xmcs2probe ./cmd/xmcs2probe
export XIAOMI_USER_ID=123456789
export XIAOMI_PASS_TOKEN='V1:...'
./bin/xmcs2probe -region de -did 123456789 -quality sd -out /tmp/test.h265 -v
ffplay /tmp/test.h265
```

- **`did`**: el ID de dispositivo de la cámara. Aparece en los diagnósticos de la integración y en
  el registro de dispositivos de HA (identificador `xiaomi_cloud_camera`).
- **`passToken`**: la integración de HA lo guarda en `.storage/core.config_entries`, en
  `credentials.pass_token` (archivo privado de tu HA). También puedes sacarlo con
  Xiaomi-cloud-tokens-extractor.
  - No lo pegues en issues ni en logs.
  - Las credenciales se leen solo de variables de entorno para que no queden en el historial de la
    shell.

Otras opciones:
- `-lan IP`: usa el método de go2rtc en LAN, para comparar.
- `-decode-init`: decodifica un `init_string` leído de la entrada estándar.

## Qué compartir si falla

La salida de `-v`. No contiene tokens: el DID y las IPs públicas salen enmascarados. Los
mensajes de error indican la fase en la que se quedó:
- **Sin respuesta de los servidores:** el UDP 32100 está bloqueado o el cifrado es incorrecto.
- **Sin dirección de la cámara:** la cámara está offline o hace falta DSK.
- **Fallo del "hole punching":** hace falta el relay.

## Licencias

Reutiliza código de go2rtc (MIT), en `pkg/cs2/conn.go` y `pkg/miss/client.go`, y lo usa como
dependencia. Ver `NOTICE`.
