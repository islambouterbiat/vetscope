"""Sécurité : hachage des mots de passe, jetons de session, URL signées."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from .config import get_settings

_ph = PasswordHasher()  # Argon2id, paramètres recommandés par défaut
ALGO = "HS256"
SESSION_COOKIE = "vetscope_session"


# ------------------------------------------------------------------ mots de passe
def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def password_problems(password: str) -> list[str]:
    """Règles minimales de robustesse (renvoie la liste des problèmes)."""
    problems = []
    if len(password) < 10:
        problems.append("Au moins 10 caractères.")
    if not re.search(r"[A-Za-z]", password):
        problems.append("Au moins une lettre.")
    if not re.search(r"\d", password):
        problems.append("Au moins un chiffre.")
    return problems


# --------------------------------------------------------------- jetons de session
def create_access_token(user_id: int, token_version: int) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "tv": token_version,
        "iat": now,
        "exp": now + timedelta(minutes=s.access_token_minutes),
        "typ": "access",
    }
    return jwt.encode(payload, s.secret_key, algorithm=ALGO)


def decode_access_token(token: str) -> dict | None:
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=[ALGO])
    except jwt.PyJWTError:
        return None
    if payload.get("typ") != "access":
        return None
    return payload


# --------------------------------------------------------- jetons de réinitialisation
def new_reset_token() -> tuple[str, str]:
    """Renvoie (jeton en clair à envoyer, empreinte à stocker)."""
    token = secrets.token_urlsafe(32)
    return token, sha256_hex(token.encode())


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------- URL signées (fichiers)
def sign_file_key(kind: str, file_id: int, ttl: int | None = None) -> str:
    """Produit un jeton temporaire donnant accès à UN fichier précis."""
    s = get_settings()
    exp = int(time.time()) + (ttl or s.signed_url_seconds)
    msg = f"{kind}:{file_id}:{exp}".encode()
    sig = hmac.new(s.secret_key.encode(), msg, hashlib.sha256).hexdigest()[:40]
    return f"{exp}.{sig}"


def verify_file_signature(kind: str, file_id: int, token: str) -> bool:
    try:
        exp_s, sig = token.split(".", 1)
        exp = int(exp_s)
    except ValueError:
        return False
    if exp < time.time():
        return False
    msg = f"{kind}:{file_id}:{exp}".encode()
    expected = hmac.new(get_settings().secret_key.encode(), msg, hashlib.sha256).hexdigest()[:40]
    return hmac.compare_digest(expected, sig)


# ------------------------------------------------- limitation des tentatives
class RateLimiter:
    """Limiteur simple en mémoire (par clé), suffisant pour une instance unique."""

    def __init__(self, max_events: int, window_seconds: int):
        self.max = max_events
        self.window = window_seconds
        self.events: dict[str, deque] = defaultdict(deque)

    def hit(self, key: str) -> bool:
        """Enregistre un événement ; renvoie False si la limite est dépassée."""
        now = time.monotonic()
        q = self.events[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.max:
            return False
        q.append(now)
        return True

    def reset(self, key: str) -> None:
        self.events.pop(key, None)


login_limiter = RateLimiter(max_events=10, window_seconds=15 * 60)
reset_limiter = RateLimiter(max_events=5, window_seconds=60 * 60)
