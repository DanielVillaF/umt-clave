"""¿El escritorio está en modo oscuro? Se pregunta al sistema porque Qt no siempre lo sabe: en Hyprland
y otros escritorios sin tema de plataforma, `prefers-color-scheme` se queda siempre en claro.

Linux: portal del escritorio (org.freedesktop.appearance), con el QtDBus que ya trae la app.
Windows: registro (AppsUseLightTheme). Si no se puede saber, None: decide el motor web.
"""
from __future__ import annotations

import sys


def _windows() -> bool | None:
    import winreg
    key = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
        return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0


def _portal() -> bool | None:
    from PySide6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage
    portal = QDBusInterface("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                            "org.freedesktop.portal.Settings", QDBusConnection.sessionBus())
    portal.setTimeout(1000)   # un portal colgado no puede retrasar el arranque
    reply = portal.call("Read", "org.freedesktop.appearance", "color-scheme")
    if reply.type() != QDBusMessage.MessageType.ReplyMessage or not reply.arguments():
        return None
    value = reply.arguments()[0]
    while hasattr(value, "variant"):   # el portal devuelve una variante dentro de otra
        value = value.variant()
    return {1: True, 2: False}.get(value)   # 0 = sin preferencia


def system_dark() -> bool | None:
    try:
        return _windows() if sys.platform == "win32" else _portal()
    except Exception:  # noqa: BLE001 — sin D-Bus, sin portal o sin clave: no se sabe
        return None
