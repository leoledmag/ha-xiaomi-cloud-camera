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

Descarga el ejecutable para tu sistema desde la *release* de prueba, o compílalo con Go 1.26:

```bash
cd streamer
go build -o bin/xmcs2probe ./cmd/xmcs2probe
```

1. Lista tus cámaras. Te pide la cuenta y la contraseña; si Xiaomi lo exige, también un captcha
   (guarda `xiaomi-captcha.jpg`) o el código que te envía por SMS o correo:

   ```bash
   ./xmcs2probe -region de
   ```

2. Prueba el vídeo remoto con el `did` que salió en el paso 1:

   ```bash
   ./xmcs2probe -region de -did 123456789 -out prueba.h265 -v
   ```

3. Si sale `OK`, abre `prueba.h265` con VLC o con `ffplay`.

La contraseña no se muestra al escribirla ni se guarda. Lo que sí se guarda, tras el primer
inicio de sesión, es la sesión (`passToken`), en tu carpeta de usuario:
`%APPDATA%\xmcs2probe\session.json` en Windows y `~/.config/xmcs2probe/session.json` en
Linux. Así Xiaomi no te pide un código en cada ejecución; limita cuántos envía al día (error
70022). `-logout` la borra.

Como alternativa sin contraseña, puedes usar las variables de entorno `XIAOMI_USER_ID` y
`XIAOMI_PASS_TOKEN`. La integración de HA guarda el token en `.storage/core.config_entries`. No
lo pegues en issues ni en logs.

Otras opciones:
- `-quality hd|sd|auto`.
- `-audio`.
- `-lan IP`: usa el método de go2rtc en la red local, para comparar.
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
