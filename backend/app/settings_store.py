"""Paramètres généraux modifiables par l'administrateur (stockés en base)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from .models import AppSetting

DEFAULTS: dict[str, Any] = {
    # Import d'images
    "max_file_mb": 20,
    "max_images_per_analysis": 5,
    "min_image_side_px": 256,
    # Inscription
    "registration_open": True,
    # Fonction « demander une vérification experte »
    "expert_review_enabled": True,
    # Utilisation de fiches non validées comme références (désactivé par défaut ;
    # si activé, les candidats concernés sont clairement signalés).
    "include_unvalidated_references": False,
    # Nombre de candidats affichés
    "top_k_candidates": 3,
    # Conservation : les analyses non enregistrées sont supprimées après N heures.
    "unsaved_retention_hours": 24,
    # Conservation des analyses enregistrées (0 = illimité, jusqu'à suppression).
    "saved_retention_days": 0,
}


def get_setting(db: Session, key: str) -> Any:
    row = db.get(AppSetting, key)
    return row.value if row is not None else DEFAULTS.get(key)


def all_settings(db: Session) -> dict[str, Any]:
    out = dict(DEFAULTS)
    for row in db.query(AppSetting).all():
        out[row.key] = row.value
    return out


def set_setting(db: Session, key: str, value: Any) -> None:
    if key not in DEFAULTS:
        raise KeyError(key)
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value))
    else:
        row.value = value
