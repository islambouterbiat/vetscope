"""Crée (ou promeut) un compte administrateur — à utiliser au premier déploiement.

    python -m scripts.create_admin admin@exemple.org "Nom Prénom"

Le mot de passe est demandé de façon interactive (jamais en argument ni dans le code).
"""
from __future__ import annotations

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db import SessionLocal  # noqa: E402
from app.models import Role, User  # noqa: E402
from app.referential import ensure_referential  # noqa: E402
from app.security import hash_password, password_problems  # noqa: E402


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    email, name = sys.argv[1].lower(), sys.argv[2]
    pwd = getpass.getpass("Mot de passe : ")
    if pwd != getpass.getpass("Confirmation : "):
        raise SystemExit("Les mots de passe ne correspondent pas.")
    if problems := password_problems(pwd):
        raise SystemExit("Mot de passe trop faible : " + " ".join(problems))
    with SessionLocal() as db:
        ensure_referential(db)
        u = db.query(User).filter(User.email == email).first()
        if u is None:
            u = User(email=email, full_name=name)
            db.add(u)
        u.role = Role.admin
        u.can_validate_library = True
        u.is_active = True
        u.password_hash = hash_password(pwd)
        db.commit()
    print(f"Administrateur prêt : {email}")


if __name__ == "__main__":
    main()
