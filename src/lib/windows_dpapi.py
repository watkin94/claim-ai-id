from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
from typing import Optional


# Minimal DPAPI wrapper (CurrentUser scope by default).
# No external dependencies, works with standard Python on Windows.

CRYPTPROTECT_UI_FORBIDDEN = 0x1


class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _blob_from_bytes(data: bytes) -> DATA_BLOB:
    buf = ctypes.create_string_buffer(data)
    return DATA_BLOB(cbData=len(data), pbData=ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))


def _bytes_from_blob(blob: DATA_BLOB) -> bytes:
    if not blob.pbData or blob.cbData == 0:
        return b""
    return ctypes.string_at(blob.pbData, blob.cbData)


def protect(plaintext: bytes, *, entropy: Optional[bytes] = None) -> bytes:
    if plaintext is None:
        raise ValueError("plaintext is required")

    in_blob = _blob_from_bytes(plaintext)
    ent_blob = _blob_from_bytes(entropy) if entropy else DATA_BLOB()
    out_blob = DATA_BLOB()

    # BOOL CryptProtectData(
    #   DATA_BLOB *pDataIn, LPCWSTR szDataDescr, DATA_BLOB *pOptionalEntropy,
    #   PVOID pvReserved, CRYPTPROTECT_PROMPTSTRUCT *pPromptStruct,
    #   DWORD dwFlags, DATA_BLOB *pDataOut
    # )
    if not ctypes.windll.crypt32.CryptProtectData(  # type: ignore[attr-defined]
        ctypes.byref(in_blob),
        None,
        ctypes.byref(ent_blob) if entropy else None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    ):
        raise ctypes.WinError()

    try:
        return _bytes_from_blob(out_blob)
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)  # type: ignore[attr-defined]


def unprotect(ciphertext: bytes, *, entropy: Optional[bytes] = None) -> bytes:
    if ciphertext is None:
        raise ValueError("ciphertext is required")

    in_blob = _blob_from_bytes(ciphertext)
    ent_blob = _blob_from_bytes(entropy) if entropy else DATA_BLOB()
    out_blob = DATA_BLOB()

    if not ctypes.windll.crypt32.CryptUnprotectData(  # type: ignore[attr-defined]
        ctypes.byref(in_blob),
        None,
        ctypes.byref(ent_blob) if entropy else None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    ):
        raise ctypes.WinError()

    try:
        return _bytes_from_blob(out_blob)
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)  # type: ignore[attr-defined]


def protect_to_base64(plaintext: bytes, *, entropy: Optional[bytes] = None) -> str:
    return base64.b64encode(protect(plaintext, entropy=entropy)).decode("ascii")


def unprotect_from_base64(ciphertext_b64: str, *, entropy: Optional[bytes] = None) -> bytes:
    raw = base64.b64decode(ciphertext_b64.encode("ascii"))
    return unprotect(raw, entropy=entropy)

