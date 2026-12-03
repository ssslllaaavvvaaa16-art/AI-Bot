"""Current-user Windows DPAPI storage compatible with the PowerShell launcher."""
import ctypes
from ctypes import wintypes
import os

KINDS = {"MAX_TOKEN", "SMTP_PASSWORD", "WEBHOOK_SECRET"}


class Blob(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("data", ctypes.c_void_p)]


def _crypt(data, *, protect):
    if os.name != "nt":
        raise RuntimeError("DPAPI доступен в Windows")
    raw = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(raw))
    result = Blob()
    api = ctypes.WinDLL("crypt32", use_last_error=True)
    function = api.CryptProtectData if protect else api.CryptUnprotectData
    function.argtypes = (ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob))
    function.restype = wintypes.BOOL
    local_free = ctypes.WinDLL("kernel32").LocalFree
    local_free.argtypes = (ctypes.c_void_p,)
    local_free.restype = ctypes.c_void_p
    try:
        if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
            raise RuntimeError("DPAPI: секрет недоступен для текущего пользователя Windows")
        return ctypes.string_at(result.data, result.length)
    finally:
        ctypes.memset(ctypes.addressof(raw), 0, len(raw))
        if result.data:
            ctypes.memset(result.data, 0, result.length)
            local_free(result.data)


def secret_path(root, kind):
    if kind not in KINDS:
        raise ValueError("Неизвестный вид секрета")
    return root / "secrets" / (kind + ".dpapi")


def read_secret(root, kind):
    path = secret_path(root, kind)
    try:
        wire = path.read_text(encoding="ascii")
    except FileNotFoundError:
        return None
    if len(wire) > 32768:
        raise ValueError("Повреждён файл DPAPI")
    return _crypt(bytes.fromhex(wire), protect=False).decode("utf-16-le")


def save_secret(root, kind, value):
    from .release import atomic_write
    path = secret_path(root, kind)
    if not value or len(value) > 2048 or any(ord(char) < 32 for char in value):
        raise ValueError("Некорректный формат секрета")
    data = _crypt(value.encode("utf-16-le"), protect=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, data.hex().encode("ascii"))
