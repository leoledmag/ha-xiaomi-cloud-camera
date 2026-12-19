"""Excepciones del cliente de la nube de Xiaomi."""

from __future__ import annotations


class XiaomiCloudError(Exception):
    """Error genérico de la nube de Xiaomi."""


class XiaomiConnectionError(XiaomiCloudError):
    """No se ha podido contactar con los servidores de Xiaomi."""


class XiaomiAuthError(XiaomiCloudError):
    """Credenciales incorrectas o sesión caducada: hace falta volver a iniciar sesión."""


class XiaomiApiError(XiaomiCloudError):
    """La API respondió con un código de error."""

    def __init__(self, code: int | None, message: str) -> None:
        super().__init__(f"Xiaomi API error {code}: {message}")
        self.code = code
        self.message = message


class XiaomiLoginStepRequired(XiaomiCloudError):
    """El login necesita un paso adicional del usuario (captcha o verificación)."""


class XiaomiCaptchaRequired(XiaomiLoginStepRequired):
    """Xiaomi pide resolver un captcha. ``image`` contiene la imagen."""

    def __init__(self, image: bytes, content_type: str = "image/jpeg") -> None:
        super().__init__("captcha required")
        self.image = image
        self.content_type = content_type


class XiaomiVerificationRequired(XiaomiLoginStepRequired):
    """Xiaomi ha enviado un código por SMS o correo (verificación en dos pasos)."""

    def __init__(self, method: str, target: str) -> None:
        super().__init__(f"verification required via {method}")
        self.method = method  # "phone" | "email"
        self.target = target  # destino enmascarado, p. ej. "+34*****12"
