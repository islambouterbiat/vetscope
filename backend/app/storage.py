"""Stockage privé des images.

* Les fichiers sont rangés hors de tout répertoire servi publiquement.
* Ils ne sont accessibles que par l'API, via des URL signées à durée limitée.
* Si `VETSCOPE_STORAGE_ENCRYPTION_KEY` est défini, ils sont chiffrés au repos
  (Fernet / AES-128-CBC + HMAC).
* À l'import, l'original est conservé intact ; une copie « d'affichage »
  sans métadonnées (EXIF/GPS…) est produite pour l'affichage et l'analyse.
"""
from __future__ import annotations

import io
import uuid
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from .config import get_settings
from .security import sha256_hex

Image.MAX_IMAGE_PIXELS = 80_000_000  # protection « decompression bomb »

ACCEPTED_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "TIFF": "image/tiff", "BMP": "image/bmp"}
ACCEPTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}


class ImageRejected(ValueError):
    """Image refusée, avec un message compréhensible par l'utilisateur."""


@dataclass
class StoredImage:
    storage_key: str
    original_key: str
    sha256: str
    width: int
    height: int
    display_image: Image.Image  # RGB, orientation corrigée


def _fernet():
    key = get_settings().storage_encryption_key
    if not key:
        return None
    from cryptography.fernet import Fernet

    return Fernet(key.encode())


def _path(key: str) -> Path:
    root = get_settings().storage_dir.resolve()
    p = (root / key).resolve()
    if root not in p.parents:
        raise ValueError("Clé de stockage invalide")
    return p


def write_bytes(key: str, data: bytes) -> None:
    f = _fernet()
    p = _path(key)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(f.encrypt(data) if f else data)


def read_bytes(key: str) -> bytes:
    data = _path(key).read_bytes()
    f = _fernet()
    if f:
        from cryptography.fernet import InvalidToken

        try:
            return f.decrypt(data)
        except InvalidToken:
            # fichier écrit avant l'activation du chiffrement
            return data
    return data


def delete(key: str | None) -> None:
    if not key:
        return
    try:
        _path(key).unlink(missing_ok=True)
    except ValueError:
        pass


def load_image(key: str) -> Image.Image:
    return Image.open(io.BytesIO(read_bytes(key))).convert("RGB")


def ingest_image(
    data: bytes,
    filename: str | None,
    folder: str,
    max_bytes: int,
    min_side: int,
) -> StoredImage:
    """Valide puis stocke une image importée. Lève ImageRejected si refusée."""
    if not data:
        raise ImageRejected("Le fichier est vide.")
    if len(data) > max_bytes:
        raise ImageRejected(
            f"Fichier trop volumineux ({len(data) / 1e6:.1f} Mo). "
            f"Taille maximale : {max_bytes / 1e6:.0f} Mo."
        )
    ext = Path(filename or "").suffix.lower()
    if ext and ext not in ACCEPTED_EXTENSIONS:
        raise ImageRejected(
            f"Format « {ext} » non accepté. Formats acceptés : JPEG, PNG, TIFF, BMP."
        )
    # Le contenu réel est vérifié (pas seulement l'extension).
    try:
        probe = Image.open(io.BytesIO(data))
        fmt = probe.format
        probe.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
        raise ImageRejected("Le fichier n'est pas une image valide ou il est endommagé.")
    if fmt not in ACCEPTED_FORMATS:
        raise ImageRejected(
            f"Format d'image « {fmt} » non accepté. Formats acceptés : JPEG, PNG, TIFF, BMP."
        )
    img = Image.open(io.BytesIO(data))
    try:
        img = ImageOps.exif_transpose(img)
    except Exception:  # EXIF corrompu : on ignore l'orientation
        pass
    img = img.convert("RGB")
    w, h = img.size
    if min(w, h) < min_side:
        raise ImageRejected(
            f"Résolution trop faible ({w}×{h} px). Minimum : {min_side} px sur le plus petit côté."
        )

    uid = uuid.uuid4().hex
    original_key = f"{folder}/{uid}_orig{ext or '.' + fmt.lower()}"
    storage_key = f"{folder}/{uid}.png" if fmt in ("PNG", "TIFF", "BMP") else f"{folder}/{uid}.jpg"
    write_bytes(original_key, data)

    # Copie d'affichage : ré-encodée sans aucune métadonnée.
    disp = img
    if max(w, h) > 2400:
        disp = img.copy()
        disp.thumbnail((2400, 2400), Image.LANCZOS)
    buf = io.BytesIO()
    if storage_key.endswith(".png"):
        disp.save(buf, format="PNG", compress_level=6)
    else:
        disp.save(buf, format="JPEG", quality=92)
    write_bytes(storage_key, buf.getvalue())

    return StoredImage(
        storage_key=storage_key,
        original_key=original_key,
        sha256=sha256_hex(data),
        width=w,
        height=h,
        display_image=img,
    )


def media_type_for(key: str) -> str:
    return "image/png" if key.endswith(".png") else "image/jpeg"
