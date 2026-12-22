"""Dépendances FastAPI : utilisateur courant et contrôle des rôles (côté serveur)."""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .db import get_db
from .models import Analysis, Role, User
from .security import SESSION_COOKIE, decode_access_token


def _token_from_request(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.cookies.get(SESSION_COOKIE)


def get_optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    token = _token_from_request(request)
    if not token:
        return None
    payload = decode_access_token(token)
    if not payload:
        return None
    user = db.get(User, int(payload["sub"]))
    if user is None or not user.is_active or user.token_version != payload.get("tv"):
        return None
    return user


def get_current_user(user: User | None = Depends(get_optional_user)) -> User:
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentification requise.")
    return user


def require_roles(*roles: Role):
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Accès refusé pour votre rôle.")
        return user

    return checker


require_admin = require_roles(Role.admin)
require_expert = require_roles(Role.expert, Role.admin)


def can_edit_library(user: User) -> bool:
    """Création / modification des fiches : administrateurs et experts autorisés."""
    return user.role == Role.admin or (user.role == Role.expert and user.can_validate_library)


def can_validate_library(user: User) -> bool:
    return user.role == Role.admin or (user.role == Role.expert and user.can_validate_library)


def require_library_editor(user: User = Depends(get_current_user)) -> User:
    if not can_edit_library(user):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Seuls les administrateurs et les experts autorisés peuvent modifier la bibliothèque.",
        )
    return user


def can_view_analysis(user: User, analysis: Analysis) -> bool:
    """Le propriétaire voit son analyse ; experts/admins seulement si elle a été
    soumise à vérification (ou admin pour l'administration)."""
    if analysis.owner_id == user.id:
        return True
    if user.role == Role.admin:
        return True
    if user.role == Role.expert and analysis.expert_requested_at is not None:
        return True
    return False


def get_analysis_for_user(analysis_id: int, user: User, db: Session) -> Analysis:
    a = db.get(Analysis, analysis_id)
    # On renvoie 404 (et non 403) pour ne pas révéler l'existence d'une analyse.
    if a is None or not can_view_analysis(user, a):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Analyse introuvable.")
    return a
