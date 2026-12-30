"""Local Windows DPAPI and Cloud host-managed Fernet key custody for Credential Vault.

- Cloud and enterprise deployments use host-injected AEROTEST_VAULT_KEY (never persisted to repo).
- Single-operator Windows laptops can initialize a local DPAPI-protected Fernet key
  (data/local-vault.dpapi) with zero manual environment key management.
- Plaintext keys are never written to disk, logs, responses, screenshots, or packages.
"""
import ctypes
import os
import sys
from pathlib import Path
from cryptography.fernet import Fernet

from . import db
from .db import Problem, require

_CRYPTPROTECT_UI_FORBIDDEN = 0x1

if sys.platform == "win32":
    import ctypes.wintypes as wt

    class _DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
else:
    _DATA_BLOB = None


def _dpapi_path() -> Path:
    return db.DB.parent / "local-vault.dpapi"


def _dpapi_protect(raw: bytes) -> bytes:
    require(sys.platform == "win32", "Windows DPAPI is only available on Windows", 501)
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = _DATA_BLOB(len(raw), buf)
    out_blob = _DATA_BLOB()
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob), "AEROTEST-OPS-Local-Vault", None, None, None,
        _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out_blob)
    )
    require(bool(ok), "Windows DPAPI protection failed", 500)
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(blob: bytes) -> bytes:
    require(sys.platform == "win32", "Windows DPAPI is only available on Windows", 501)
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(blob, len(blob))
    in_blob = _DATA_BLOB(len(blob), buf)
    out_blob = _DATA_BLOB()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob), None, None, None, None,
        _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out_blob)
    )
    require(bool(ok), "Windows DPAPI decryption failed for current user context", 403)
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def get_vault_key() -> bytes | None:
    env_key = os.getenv("AEROTEST_VAULT_KEY", "").strip()
    if env_key:
        return env_key.encode("ascii")
    p = _dpapi_path()
    if sys.platform == "win32" and p.is_file() and not p.is_symlink():
        try:
            key = _dpapi_unprotect(p.read_bytes())
            Fernet(key)
            return key
        except Exception:
            return None
    return None


def vault_status() -> dict:
    if os.getenv("AEROTEST_VAULT_KEY", "").strip():
        return dict(ready=True, mode="enterprise_env_fernet", optional_enterprise=False,
                    detail="Host-injected Fernet key is active.")
    p = _dpapi_path()
    if sys.platform == "win32" and p.is_file():
        ok = get_vault_key() is not None
        return dict(ready=ok, mode="windows_dpapi", optional_enterprise=True,
                    detail="Local Windows DPAPI-protected Fernet vault is active." if ok else "DPAPI key unreadable by current Windows user.")
    if sys.platform != "win32":
        return dict(ready=False, mode="uninitialized", optional_enterprise=True,
                    detail="Configure AEROTEST_VAULT_KEY in your cloud host secrets manager (Windows DPAPI is local-only).")
    return dict(ready=False, mode="uninitialized", optional_enterprise=True,
                detail="Enterprise vault is optional. Initialize local Windows DPAPI vault with one click when testing login sites.")


def initialize_local_vault() -> dict:
    require(sys.platform == "win32", "Local DPAPI vault initialization requires Windows", 501)
    p = _dpapi_path()
    if not p.is_file():
        key = Fernet.generate_key()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(_dpapi_protect(key))
    return vault_status()


def remove_local_vault() -> dict:
    p = _dpapi_path()
    p.unlink(missing_ok=True)
    return vault_status()
