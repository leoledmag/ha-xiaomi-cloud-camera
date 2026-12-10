# Seguridad

## Versiones con soporte

Solo la última versión publicada recibe correcciones de seguridad.

## Cómo avisar de una vulnerabilidad

**No abras una issue pública.** Usa el aviso privado de GitHub:
[*Report a vulnerability*](https://github.com/leoledmag/ha-xiaomi-cloud-camera/security/advisories/new).

Incluye qué versión usas, cómo reproducirlo y su impacto. Responderé lo antes posible y
publicaré la corrección junto con un aviso cuando esté lista.

## Qué se considera vulnerabilidad

- Fugas de credenciales o tokens de Xiaomi (en logs, diagnósticos, almacenamiento o red).
- Acceso al vídeo de una cámara sin autorización, por ejemplo a través del servidor local del
  vídeo integrado o del complemento.
- Ejecución de código o lectura de archivos a través de la integración o del complemento.

Los fallos de seguridad de los servidores o dispositivos de Xiaomi deben comunicarse a Xiaomi.
