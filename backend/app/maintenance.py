"""Tâches de maintenance : application des règles de conservation."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from . import storage
from .audit import log_action
from .models import Analysis
from .settings_store import get_setting


def purge_expired(db: Session) -> int:
    """Supprime les analyses non enregistrées au-delà du délai de conservation, et
    les analyses enregistrées au-delà de `saved_retention_days` (si > 0)."""
    now = datetime.now(timezone.utc)
    hours = int(get_setting(db, "unsaved_retention_hours"))
    days = int(get_setting(db, "saved_retention_days"))
    victims = db.query(Analysis).filter(
        Analysis.saved.is_(False), Analysis.created_at < now - timedelta(hours=hours)
    ).all()
    if days > 0:
        victims += db.query(Analysis).filter(
            Analysis.saved.is_(True), Analysis.created_at < now - timedelta(days=days)
        ).all()
    n = 0
    for a in victims:
        keys = [(i.storage_key, i.original_key) for i in a.images]
        db.delete(a)
        db.commit()
        for k1, k2 in keys:
            storage.delete(k1)
            storage.delete(k2)
        n += 1
    if n:
        log_action(db, "maintenance.purge", None, "analysis", None, {"deleted": n})
    return n
