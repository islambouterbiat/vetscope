"""Configuration de l'application.

Toutes les valeurs sensibles (clé secrète, URL de base de données, clé de
chiffrement) viennent de variables d'environnement ou d'un fichier `.env`
qui n'est jamais versionné. Aucun secret n'est écrit dans le code.
"""
from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_prefix="VETSCOPE_", extra="ignore"
    )

    env: str = "development"  # development | production | test
    secret_key: str = ""  # obligatoire en production
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'vetscope.db').as_posix()}"
    storage_dir: Path = BACKEND_DIR / "data" / "storage"
    model_dir: Path = BACKEND_DIR / "data" / "model"
    # Clé Fernet (base64 urlsafe, 32 octets). Si définie, les fichiers image
    # sont chiffrés au repos.
    storage_encryption_key: str = ""

    access_token_minutes: int = 60 * 8
    signed_url_seconds: int = 300
    cookie_secure: bool = False  # True derrière HTTPS en production
    cors_origins: str = ""  # liste séparée par des virgules (dev uniquement)
    # Origines autorisées à afficher l'application dans un cadre (iframe), par
    # ex. "https://huggingface.co" pour une démo Hugging Face Spaces. Vide =
    # affichage en cadre interdit. Si défini, le cookie de session devient
    # SameSite=None; Secure; Partitioned (exige HTTPS).
    frame_ancestors: str = ""

    # Envoi d'e-mails (récupération de mot de passe). Sans SMTP, les e-mails
    # sont écrits dans le journal du serveur (mode développement).
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "no-reply@vetscope.local"
    public_url: str = "http://localhost:5173"

    # Moteur d'extraction de caractéristiques : "handcrafted" (par défaut, sans
    # GPU ni dépendance lourde) ou "resnet50" (nécessite torch/torchvision).
    embedder: str = "handcrafted"

    frontend_dist: Path = BACKEND_DIR.parent / "frontend" / "dist"

    @property
    def is_production(self) -> bool:
        return self.env == "production"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if not s.secret_key:
        if s.is_production:
            raise RuntimeError("VETSCOPE_SECRET_KEY doit être défini en production.")
        # Clé éphémère en développement : les sessions sont perdues au redémarrage.
        key_file = BACKEND_DIR / "data" / ".dev_secret"
        key_file.parent.mkdir(parents=True, exist_ok=True)
        if key_file.exists():
            s.secret_key = key_file.read_text().strip()
        else:
            s.secret_key = secrets.token_urlsafe(48)
            key_file.write_text(s.secret_key)
    s.storage_dir.mkdir(parents=True, exist_ok=True)
    s.model_dir.mkdir(parents=True, exist_ok=True)
    return s
