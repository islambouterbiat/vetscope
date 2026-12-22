"""Sauvegarde et restauration de VETSCOPE AI.

    python -m scripts.backup create  [--out backups/]
    python -m scripts.backup verify  backups/vetscope-AAAAMMJJ-HHMMSS.zip
    python -m scripts.backup restore backups/vetscope-AAAAMMJJ-HHMMSS.zip --force

Contenu d'une archive :
* base de données (copie cohérente SQLite via l'API de sauvegarde, ou `pg_dump`
  au format custom pour PostgreSQL) ;
* stockage privé des images (tel quel : s'il est chiffré, il le reste) ;
* répertoire du modèle (calibration + rapports) ;
* manifest.json avec l'empreinte SHA-256 de chaque fichier (vérifiée à la restauration).

La clé de chiffrement (VETSCOPE_STORAGE_ENCRYPTION_KEY) et la clé secrète ne sont
PAS incluses : elles doivent être conservées séparément (coffre de mots de passe).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from app.config import get_settings  # noqa: E402


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _sqlite_path(url: str) -> Path:
    return Path(url.replace("sqlite:///", "", 1))


def create(out_dir: Path) -> Path:
    s = get_settings()
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = out_dir / f"vetscope-{stamp}.zip"
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        if s.database_url.startswith("sqlite"):
            db_file = tmp / "database.sqlite"
            src = sqlite3.connect(_sqlite_path(s.database_url))
            dst = sqlite3.connect(db_file)
            with dst:
                src.backup(dst)  # copie cohérente même si l'application tourne
            src.close()
            dst.close()
            db_kind = "sqlite"
        else:
            db_file = tmp / "database.dump"
            url = s.database_url.replace("postgresql+psycopg://", "postgresql://")
            subprocess.run(["pg_dump", "--format=custom", "--file", str(db_file), url], check=True)
            db_kind = "postgresql"
        manifest = {"created_at": datetime.now(timezone.utc).isoformat(), "database": db_kind, "files": {}}
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(db_file, db_file.name)
            manifest["files"][db_file.name] = _sha(db_file)
            for prefix, base in (("storage", s.storage_dir), ("model", s.model_dir)):
                for p in sorted(base.rglob("*")):
                    if p.is_file():
                        arc = f"{prefix}/{p.relative_to(base).as_posix()}"
                        z.write(p, arc)
                        manifest["files"][arc] = _sha(p)
            z.writestr("manifest.json", json.dumps(manifest, indent=2))
    print(f"Sauvegarde créée : {target} ({len(manifest['files'])} fichiers)")
    return target


def verify(archive: Path) -> dict:
    with zipfile.ZipFile(archive) as z:
        manifest = json.loads(z.read("manifest.json"))
        for name, digest in manifest["files"].items():
            if hashlib.sha256(z.read(name)).hexdigest() != digest:
                raise SystemExit(f"Archive corrompue : empreinte invalide pour {name}")
    print(f"Archive valide : {len(manifest['files'])} fichiers vérifiés.")
    return manifest


def restore(archive: Path, force: bool = False) -> None:
    s = get_settings()
    manifest = verify(archive)
    has_data = any(s.storage_dir.rglob("*")) or (
        s.database_url.startswith("sqlite") and _sqlite_path(s.database_url).exists()
    )
    if has_data and not force:
        raise SystemExit("Des données existent déjà. Relancez avec --force pour les remplacer "
                         "(arrêtez l'application avant).")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp)
        if manifest["database"] == "sqlite":
            if not s.database_url.startswith("sqlite"):
                raise SystemExit("L'archive contient une base SQLite mais la configuration utilise PostgreSQL.")
            dest = _sqlite_path(s.database_url)
            dest.parent.mkdir(parents=True, exist_ok=True)
            for suffix in ("-wal", "-shm"):
                Path(str(dest) + suffix).unlink(missing_ok=True)
            shutil.copyfile(tmp / "database.sqlite", dest)
        else:
            url = s.database_url.replace("postgresql+psycopg://", "postgresql://")
            subprocess.run(["pg_restore", "--clean", "--if-exists", "--no-owner", "--dbname", url,
                            str(tmp / "database.dump")], check=True)
        for prefix, base in (("storage", s.storage_dir), ("model", s.model_dir)):
            if base.exists():
                shutil.rmtree(base)
            src = tmp / prefix
            if src.exists():
                shutil.copytree(src, base)
            else:
                base.mkdir(parents=True, exist_ok=True)
    print("Restauration terminée. Redémarrez l'application.")


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("--out", default=str(ROOT / "backups"))
    v = sub.add_parser("verify")
    v.add_argument("archive")
    r = sub.add_parser("restore")
    r.add_argument("archive")
    r.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "create":
        return create(Path(a.out))
    if a.cmd == "verify":
        return verify(Path(a.archive))
    return restore(Path(a.archive), a.force)


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    main()
