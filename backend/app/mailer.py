"""Envoi d'e-mails. Sans configuration SMTP, le message est seulement journalisé
(et enregistré dans `email_outbox`) : pratique en développement."""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from sqlalchemy.orm import Session

from .config import get_settings
from .models import EmailOutbox

log = logging.getLogger("vetscope.mail")


def send_email(db: Session, to: str, subject: str, body: str) -> None:
    s = get_settings()
    row = EmailOutbox(to=to, subject=subject, body=body, sent=False)
    db.add(row)
    if s.smtp_host:
        msg = EmailMessage()
        msg["From"] = s.smtp_from
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        try:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
                smtp.starttls()
                if s.smtp_user:
                    smtp.login(s.smtp_user, s.smtp_password)
                smtp.send_message(msg)
            row.sent = True
        except Exception:  # pragma: no cover - dépend du réseau
            log.exception("Échec d'envoi de l'e-mail à %s", to)
    else:
        log.warning("[DEV] E-mail non envoyé (SMTP non configuré) à %s : %s\n%s", to, subject, body)
    db.commit()
