"""Initialise une instance de DÉMONSTRATION complète.

    python -m scripts.seed_demo [--reset]

1. applique les migrations et les référentiels ;
2. crée des comptes de démonstration (mots de passe aléatoires écrits dans
   data/DEMO_ACCOUNTS.txt — jamais dans le code) ;
3. génère un jeu d'images SYNTHÉTIQUES séparé par groupes de provenance
   (bibliothèque / validation / test) ;
4. crée les fiches et importe les images « bibliothèque » ;
5. lance l'évaluation (calibration des seuils sur validation, rapport sur test) ;
6. copie quelques images de test dans ../demo_images pour essayer l'interface.
"""
from __future__ import annotations

import argparse
import csv
import secrets
import shutil
import string
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import storage  # noqa: E402
from app.ai.service import compute_reference_embedding, index_manager  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    Organism,
    OrganismCategory,
    ProfileType,
    ReferenceImage,
    Role,
    SampleType,
    SheetStatus,
    Species,
    User,
)
from app.referential import ensure_referential  # noqa: E402
from app.security import hash_password  # noqa: E402
from seed_data import DEMO_NOTE, DRAFT_ORGANISMS, ORGANISMS, REFS_PARASITO  # noqa: E402
from synthetic import KNOWN, UNKNOWN, random_scope, render  # noqa: E402

GROUPS_KNOWN = 10  # 0-5 bibliothèque, 6-7 validation, 8-9 test
GROUPS_UNKNOWN = 6  # 0-2 validation, 3-5 test
PER_GROUP = 6

TECHNIQUE = {"feces": "Flottaison", "blood": "Frottis sanguin — May-Grünwald-Giemsa",
             "skin": "Raclage cutané profond", "mycology": "Bleu coton au lactophénol"}


def _password() -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(14)) + secrets.choice(string.digits)


def split_of(g: int, known: bool) -> str:
    if known:
        return "library" if g < 6 else ("val" if g < 8 else "test")
    return "val" if g < 3 else "test"


def generate_dataset(out: Path, seed: int = 2026) -> Path:
    rng = np.random.default_rng(seed)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    names = {o["key"]: o["scientific_name"] for o in ORGANISMS}
    for cls, (_, sample_type) in list(KNOWN.items()) + list(UNKNOWN.items()):
        known = cls in KNOWN
        for g in range(GROUPS_KNOWN if known else GROUPS_UNKNOWN):
            scope = random_scope(rng)  # un « microscope » par groupe de provenance
            group = f"{cls}-src{g:02d}"
            for k in range(PER_GROUP):
                img = render(cls, rng, scope)
                rel = Path(cls) / f"{group}_{k}.png"
                (out / rel).parent.mkdir(parents=True, exist_ok=True)
                Image.fromarray(img).save(out / rel)
                rows.append({"path": rel.as_posix(), "label": names[cls] if known else "unknown",
                             "group": group, "split": split_of(g, known), "sample_type": sample_type,
                             "species": "", "key": cls})
    with (out / "all.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    with (out / "manifest.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["path", "label", "group", "split", "sample_type", "species"])
        w.writeheader()
        for r in rows:
            if r["split"] in ("val", "test"):
                w.writerow({k: r[k] for k in w.fieldnames})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="Efface la base et le stockage avant de commencer")
    ap.add_argument("--skip-eval", action="store_true")
    args = ap.parse_args(argv)
    s = get_settings()
    data_dir = ROOT / "data"

    if args.reset:
        if not s.database_url.startswith("sqlite"):
            raise SystemExit("--reset n'est autorisé qu'avec SQLite (sécurité).")
        from app.db import engine

        engine.dispose()
        db_path = Path(s.database_url.replace("sqlite:///", ""))
        for p in (db_path, Path(str(db_path) + "-wal"), Path(str(db_path) + "-shm")):
            p.unlink(missing_ok=True)
        shutil.rmtree(s.storage_dir, ignore_errors=True)
        s.storage_dir.mkdir(parents=True, exist_ok=True)
        for f in ("calibration.json", "evaluation_report.json", "evaluation_report.md"):
            (s.model_dir / f).unlink(missing_ok=True)

    print("1/6 Migrations…")
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, check=True)

    with SessionLocal() as db:
        ensure_referential(db)
        if db.query(Organism).count():
            raise SystemExit("La bibliothèque n'est pas vide : utilisez --reset pour réinitialiser la démo.")

        print("2/6 Comptes de démonstration…")
        accounts = [
            ("admin@vetscope.local", "Administrateur Démo", Role.admin, ProfileType.other, True),
            ("expert@vetscope.local", "Dr Expert Démo", Role.expert, ProfileType.veterinarian, True),
            ("veto@vetscope.local", "Dr Vétérinaire Démo", Role.user, ProfileType.veterinarian, False),
            ("etudiant@vetscope.local", "Étudiant Démo", Role.user, ProfileType.student, False),
        ]
        creds = []
        users = {}
        for email, name, role, ptype, can_val in accounts:
            u = db.query(User).filter(User.email == email).first()
            pwd = _password()
            if u is None:
                u = User(email=email, full_name=name, role=role, profile_type=ptype,
                         can_validate_library=can_val, organization="Démonstration")
                db.add(u)
            u.password_hash = hash_password(pwd)
            creds.append((email, role.value, pwd))
            users[role] = u
        db.commit()
        cred_file = data_dir / "DEMO_ACCOUNTS.txt"
        cred_file.write_text(
            "Comptes de DÉMONSTRATION (fichier local, ne pas versionner, ne pas utiliser en production)\n\n"
            + "\n".join(f"{e:28s} rôle={r:7s} mot de passe={p}" for e, r, p in creds) + "\n",
            encoding="utf-8",
        )

        print("3/6 Génération du jeu d'images synthétiques…")
        ds = generate_dataset(data_dir / "demo_dataset")
        rows = list(csv.DictReader((ds / "all.csv").open(encoding="utf-8")))

        print("4/6 Création des fiches et import des images de référence…")
        expert = users[Role.expert]
        species = {x.code: x for x in db.query(Species).all()}
        stypes = {x.code: x for x in db.query(SampleType).all()}
        now = datetime.now(timezone.utc)
        org_by_key = {}
        for o in ORGANISMS:
            org = Organism(
                scientific_name=o["scientific_name"], common_name=o.get("common_name"),
                category=OrganismCategory(o["category"]), group_name=o.get("group_name"),
                morphology=o.get("morphology"), morphology_features=o.get("morphology_features", []),
                size_range=o.get("size_range"), preparation_techniques=o.get("preparation_techniques"),
                staining=o.get("staining"), magnification=o.get("magnification"), diseases=o.get("diseases"),
                clinical_signs=o.get("clinical_signs"), differentials=o.get("differentials"),
                confirmation_methods=o.get("confirmation_methods"),
                references=o.get("references", REFS_PARASITO), notes=DEMO_NOTE,
                status=SheetStatus.validated, validated_at=now, validated_by_id=expert.id,
                created_by_id=users[Role.admin].id,
                species=[species[c] for c in o["species"]], sample_types=[stypes[c] for c in o["sample_types"]],
            )
            db.add(org)
            org_by_key[o["key"]] = org
        for o in DRAFT_ORGANISMS:
            db.add(Organism(
                scientific_name=o["scientific_name"], common_name=o.get("common_name"),
                category=OrganismCategory(o["category"]), group_name=o.get("group_name"),
                morphology=o.get("morphology"), morphology_features=o.get("morphology_features", []),
                preparation_techniques=o.get("preparation_techniques"),
                confirmation_methods=o.get("confirmation_methods"), references=REFS_PARASITO,
                notes="Fiche en cours de rédaction (démonstration du cycle de validation).",
                status=SheetStatus(o["status"]), created_by_id=users[Role.admin].id,
                species=[species[c] for c in o["species"]], sample_types=[stypes[c] for c in o["sample_types"]],
            ))
        db.commit()

        lib_rows = [r for r in rows if r["split"] == "library"]
        for i, r in enumerate(lib_rows):
            org = org_by_key[r["key"]]
            data = (ds / r["path"]).read_bytes()
            st = storage.ingest_image(data, Path(r["path"]).name, f"library/{org.id}",
                                      max_bytes=20_000_000, min_side=256)
            ref = ReferenceImage(
                organism_id=org.id, storage_key=st.storage_key, original_key=st.original_key, sha256=st.sha256,
                width=st.width, height=st.height, caption="Image synthétique de démonstration",
                species_code=org.species[0].code, sample_type_code=r["sample_type"],
                technique=TECHNIQUE[r["sample_type"]], magnification="simulé",
                microscope=f"Microscope simulé ({r['group']})",
                source="VETSCOPE — générateur d'images synthétiques (scripts/synthetic.py)",
                license="Images générées par programme — libres d'usage pour la démonstration",
                credit="VETSCOPE AI", source_group=r["group"], is_synthetic=True, created_by_id=expert.id,
            )
            compute_reference_embedding(db, ref, st.display_image)
            db.add(ref)
            if (i + 1) % 48 == 0:
                db.commit()
                print(f"   {i + 1}/{len(lib_rows)}")
        db.commit()
        index_manager.invalidate()

    if not args.skip_eval:
        print("5/6 Évaluation et calibration…")
        from evaluate import main as evaluate_main

        evaluate_main(["--holdout", str(ds / "manifest.csv"), "--description",
                       "Jeu SYNTHÉTIQUE de démonstration : 8 organismes, 4 types d'inconnus, groupes de "
                       "provenance séparés (bibliothèque / validation / test)."])

    print("6/6 Images d'essai pour l'interface…")
    demo_dir = ROOT.parent / "demo_images"
    shutil.rmtree(demo_dir, ignore_errors=True)
    demo_dir.mkdir(exist_ok=True)
    picked = {}
    for r in rows:
        if r["split"] == "test" and r["key"] not in picked:
            picked[r["key"]] = r
    for key, r in picked.items():
        prefix = "inconnu_" if r["label"] == "unknown" else ""
        shutil.copy(ds / r["path"], demo_dir / f"{prefix}{key}_{r['sample_type']}.png")
    # exemple d'image floue et de fichier refusé
    im = Image.open(ds / picked["strongyle"]["path"])
    from PIL import ImageFilter

    im.filter(ImageFilter.GaussianBlur(6)).save(demo_dir / "flou_strongyle_feces.png")
    (demo_dir / "fichier_non_accepte.txt").write_text("Ceci n'est pas une image.", encoding="utf-8")
    print(f"\nTerminé. Comptes : {data_dir / 'DEMO_ACCOUNTS.txt'} — images d'essai : {demo_dir}")


if __name__ == "__main__":
    main()
