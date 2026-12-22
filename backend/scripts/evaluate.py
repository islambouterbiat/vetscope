"""Évaluation et calibration du moteur de comparaison.

Usage :
    python -m scripts.evaluate --holdout data/demo_dataset/manifest.csv

Le fichier `manifest.csv` décrit un jeu d'images ÉTIQUETÉES ET ABSENTES DE LA
BIBLIOTHÈQUE, avec les colonnes :
    path, label, group, split, sample_type, species
* label : nom scientifique EXACT d'une fiche, ou « unknown » (organisme absent de
  la bibliothèque, artefact…) ;
* group : provenance (cas, animal, lame, source) ; un groupe présent dans la
  bibliothèque est automatiquement exclu (pas de fuite entre référence et test) ;
* split : « val » (sert à choisir les seuils) ou « test » (sert UNIQUEMENT au rapport).

Sorties (dans VETSCOPE_MODEL_DIR) :
* calibration.json : modèle de confiance + seuils utilisés par l'application ;
* evaluation_report.json / .md : métriques par classe, matrice de confusion,
  couverture, cas inconnus, images dégradées.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from app.ai.core import Calibration, confidence_features, decide  # noqa: E402
from app.ai.quality import DEFAULT_THRESHOLDS, judge, measure  # noqa: E402
from app.ai.service import calibration_path, embedder, index_manager  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Organism, ReferenceImage  # noqa: E402

DEGRADATIONS = {
    "flou_fort": lambda im: im.filter(ImageFilter.GaussianBlur(5)),
    "sous_exposition": lambda im: ImageEnhance.Brightness(im).enhance(0.25),
}


def _search(index, organisms, img, sample_type):
    allowed = {o.id for o in organisms.values() if any(s.code == sample_type for s in o.sample_types)}
    return index.search(embedder().embed(img), allowed)


def _fit_confidence(X, y):
    from sklearn.linear_model import LogisticRegression

    if len(set(y)) < 2:
        # Cas dégénéré (toujours juste ou toujours faux) : modèle prudent par défaut.
        return [8.0, 20.0, 6.0], -9.0
    lr = LogisticRegression(class_weight="balanced", max_iter=1000)
    lr.fit(X, y)
    return [float(c) for c in lr.coef_[0]], float(lr.intercept_[0])


def _threshold_for_precision(p, correct, eligible, target):
    """Plus petit seuil t tel que la précision des propositions acceptées ≥ cible."""
    best = None
    for t in sorted(set(np.round(p, 4))) + [1.01]:
        acc = eligible & (p >= t)
        if acc.sum() == 0:
            continue
        prec = correct[acc].mean()
        if prec >= target:
            best = float(t)
            break
    return best if best is not None else 0.999


def calibrate_quality(known_val):
    """Seuils de netteté / contraste choisis sur la validation : une image propre ne
    doit (presque) jamais être refusée, une image fortement floue doit l'être."""
    t = dict(DEFAULT_THRESHOLDS)
    clean = [r["qm"] for r in known_val if r["variant"] == "propre"]
    blurred = [r["qm"] for r in known_val if r["variant"] == "flou_fort"]
    if clean:
        c_sharp = float(np.percentile([m["sharpness"] for m in clean], 1))
        b_sharp = float(np.percentile([m["sharpness"] for m in blurred], 99)) if blurred else 0.0
        if b_sharp < c_sharp:
            t["blur_bad"] = round(float(np.sqrt(max(b_sharp, 0.5) * c_sharp)), 2)  # moyenne géométrique
        else:
            t["blur_bad"] = round(min(t["blur_bad"], c_sharp * 0.8), 2)
        t["blur_warn"] = round(max(t["blur_bad"] * 1.5, min(t["blur_warn"], float(
            np.percentile([m["sharpness"] for m in clean], 10)))), 2)
        c_con = float(np.percentile([m["contrast"] for m in clean], 1))
        t["contrast_low"] = round(min(t["contrast_low"], c_con * 0.8), 2)
    return t


def per_class_metrics(y_true, y_pred, labels):
    out = {}
    for lab in labels:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == lab and p == lab)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != lab and p == lab)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == lab and p != lab)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        out[lab] = {"precision": round(prec, 3), "recall": round(rec, 3), "f1": round(f1, 3),
                    "support": tp + fn}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--holdout", required=True)
    ap.add_argument("--target-precision", type=float, default=0.95)
    ap.add_argument("--description", default="")
    args = ap.parse_args(argv)

    manifest = Path(args.holdout)
    base = manifest.parent
    rows = list(csv.DictReader(manifest.open(encoding="utf-8")))
    s = get_settings()

    with SessionLocal() as db:
        index_manager.invalidate()
        calib_file = calibration_path()
        if calib_file.exists():
            calib_file.unlink()  # on repart de zéro (pas d'effet du calibrage précédent)
        index = index_manager.get(db)
        organisms = {o.id: o for o in db.query(Organism).all()}
        by_name = {o.scientific_name: o.id for o in organisms.values()}
        lib_groups = {g for (g,) in db.query(ReferenceImage.source_group).distinct() if g}
        n_refs = len(index)
        ref_classes = Counter(organisms[m.organism_id].scientific_name for m in index.metas)

    leaked = [r for r in rows if r["group"] in lib_groups]
    rows = [r for r in rows if r["group"] not in lib_groups]
    if leaked:
        print(f"⚠ {len(leaked)} images exclues : leur groupe de provenance est présent dans la bibliothèque.")
    unknown_labels = [r["label"] for r in rows if r["label"] != "unknown" and r["label"] not in by_name]
    if unknown_labels:
        raise SystemExit(f"Étiquettes inconnues (aucune fiche) : {sorted(set(unknown_labels))}")

    print(f"Bibliothèque : {n_refs} images de référence, {len(ref_classes)} organismes.")
    records = []
    with SessionLocal() as db:
        organisms = {o.id: o for o in db.query(Organism).all()}
        index = index_manager.get(db)
        for i, r in enumerate(rows):
            img = Image.open(base / r["path"]).convert("RGB")
            variants = [("propre", img)]
            if r["label"] != "unknown":
                variants += [(k, f(img)) for k, f in DEGRADATIONS.items()]
            for vname, im in variants:
                srch = _search(index, organisms, im, r["sample_type"])
                qm = measure(im)
                top = srch["classes"][0]["organism_id"] if srch["classes"] else None
                top3 = [c["organism_id"] for c in srch["classes"][:3]]
                true_id = by_name.get(r["label"])
                records.append({
                    "split": r["split"], "label": r["label"], "true_id": true_id, "variant": vname,
                    "group": r["group"], "search": srch, "qm": qm,
                    "feats": confidence_features(srch), "top": top, "top3": top3,
                    "correct": bool(true_id is not None and top == true_id),
                })
            if (i + 1) % 50 == 0:
                print(f"  {i + 1}/{len(rows)} images traitées")

    # ---------------------------------------------------------------- calibration (validation)
    val = [r for r in records if r["split"] == "val"]
    qthr = calibrate_quality([r for r in val if r["label"] != "unknown"])
    for r in records:
        r["quality"] = judge(r["qm"], qthr)["level"]
    test = [r for r in records if r["split"] == "test"]
    if not val or not test:
        raise SystemExit("Le manifeste doit contenir des images 'val' ET 'test'.")
    known_clean_val = [r for r in val if r["label"] != "unknown" and r["variant"] == "propre"]
    tau_ood = float(np.percentile([r["feats"][2] for r in known_clean_val], 2))

    X = np.array([r["feats"] for r in val])
    y = np.array([int(r["correct"]) for r in val])
    coef, intercept = _fit_confidence(X, y)
    tmp = Calibration(embedder().version, coef, intercept, tau_ood, 0.5, 0.9, args.target_precision)
    p = np.array([tmp.probability(f) for f in X])
    eligible = np.array([(r["feats"][2] >= tau_ood) and r["quality"] != "insufficient" for r in val])
    t_accept = _threshold_for_precision(p, y.astype(bool), eligible, args.target_precision)
    t_high = max(t_accept, _threshold_for_precision(p, y.astype(bool), eligible, 0.99))

    now = datetime.now(timezone.utc)
    calib = Calibration(
        embedder_version=embedder().version, coef=coef, intercept=intercept, tau_ood=tau_ood,
        t_accept=t_accept, t_high=t_high, target_precision=args.target_precision,
        quality_thresholds=qthr,
        model_version=f"{embedder().version}+cal-{now:%Y%m%d-%H%M}",
        created_at=now.isoformat(),
        dataset={
            "description": args.description or f"Jeu de validation : {manifest.name}",
            "library_images": n_refs,
            "library_classes": len(ref_classes),
            "val_images": len({(r['group'], r['label']) for r in val}),
            "val_records": len(val),
            "test_records": len(test),
            "excluded_leaking_images": len(leaked),
        },
    )

    # ---------------------------------------------------------------- évaluation (test)
    def decisions(recs):
        return [decide(r["search"], [r["quality"]], calib) for r in recs]

    names = {v: k for k, v in by_name.items()}
    known_clean = [r for r in test if r["label"] != "unknown" and r["variant"] == "propre"]
    y_true = [r["label"] for r in known_clean]
    y_pred = [names.get(r["top"], "—") for r in known_clean]
    labels = sorted(set(y_true))
    confusion = {t: dict(Counter(p for tt, p in zip(y_true, y_pred) if tt == t)) for t in labels}
    top1 = float(np.mean([r["correct"] for r in known_clean]))
    top3 = float(np.mean([r["true_id"] in r["top3"] for r in known_clean]))

    def selective(recs):
        ds = decisions(recs)
        acc = [(r, d) for r, d in zip(recs, ds) if d["decision"] == "match"]
        return {
            "n": len(recs),
            "coverage": round(len(acc) / len(recs), 3) if recs else 0,
            "accuracy_when_proposed": round(float(np.mean([r["correct"] for r, _ in acc])), 3) if acc else None,
            "wrong_proposals": sum(1 for r, _ in acc if not r["correct"]),
            "decisions": dict(Counter(d["decision"] for d in ds)),
        }

    unknown_test = [r for r in test if r["label"] == "unknown"]
    per_unknown = defaultdict(list)
    for r, d in zip(unknown_test, decisions(unknown_test)):
        per_unknown[r["group"].split("-")[0]].append(d["decision"])
    degraded = {k: selective([r for r in test if r["variant"] == k]) for k in DEGRADATIONS}

    report = {
        "created_at": now.isoformat(),
        "model_version": calib.model_version,
        "embedder": calib.embedder_version,
        "method": "Recherche par similarité (k plus proches voisins, agrégation par organisme) + "
                  "confiance calibrée par régression logistique sur le jeu de validation + abstention.",
        "dataset": calib.dataset,
        "thresholds": {"tau_ood": round(tau_ood, 4), "t_accept": round(t_accept, 4),
                       "t_high": round(t_high, 4), "target_precision": args.target_precision,
                       "quality": qthr},
        "closed_set": {"top1_accuracy": round(top1, 3), "top3_accuracy": round(top3, 3),
                       "n": len(known_clean), "per_class": per_class_metrics(y_true, y_pred, labels),
                       "confusion_matrix": confusion},
        "selective_known_clean": selective(known_clean),
        "unknown": {
            "n": len(unknown_test),
            "abstention_rate": round(float(np.mean([d["decision"] != "match"
                                                    for d in decisions(unknown_test)])), 3) if unknown_test else None,
            "by_type": {k: dict(Counter(v)) for k, v in per_unknown.items()},
        },
        "degraded": degraded,
        "limits": [
            "Les métriques ne valent que pour la distribution du jeu évalué ; elles ne garantissent pas "
            "les performances sur d'autres microscopes, préparations ou organismes.",
            "La confiance est calibrée image par image ; pour une analyse à plusieurs images, elle reste "
            "indicative.",
            "Les organismes absents de la bibliothèque ne peuvent jamais être proposés : le système doit "
            "alors s'abstenir (taux d'abstention sur inconnus ci-dessus).",
        ],
    }
    with SessionLocal() as db:
        synth = db.query(ReferenceImage).filter(ReferenceImage.is_synthetic.is_(True)).count()
    if synth:
        report["limits"].insert(0, f"ATTENTION : {synth} images de la bibliothèque sont SYNTHÉTIQUES. "
                                   "Ces résultats démontrent la méthode, PAS une performance clinique.")
    calib.validation_summary = {"top1_accuracy_test": report["closed_set"]["top1_accuracy"],
                                "coverage_test": report["selective_known_clean"]["coverage"],
                                "accuracy_when_proposed_test": report["selective_known_clean"]["accuracy_when_proposed"],
                                "unknown_abstention_test": report["unknown"]["abstention_rate"]}
    calib.save(calibration_path())
    (s.model_dir / "evaluation_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False),
                                                        encoding="utf-8")
    md = to_markdown(report)
    (s.model_dir / "evaluation_report.md").write_text(md, encoding="utf-8")
    index_manager.invalidate()
    print(md)
    return report


def to_markdown(r: dict) -> str:
    cs = r["closed_set"]
    lines = [
        f"# Rapport d'évaluation — {r['model_version']}",
        "",
        f"Date : {r['created_at']}  ",
        f"Méthode : {r['method']}",
        "",
        "## Données",
        "",
        *[f"- {k} : {v}" for k, v in r["dataset"].items()],
        "",
        "## Seuils (choisis sur le jeu de VALIDATION uniquement)",
        "",
        f"- Seuil hors domaine (similarité du plus proche voisin) : {r['thresholds']['tau_ood']}",
        f"- Confiance minimale pour proposer une correspondance : {r['thresholds']['t_accept']} "
        f"(précision cible {r['thresholds']['target_precision']:.0%})",
        f"- Confiance « élevée » : {r['thresholds']['t_high']}",
        f"- Qualité : netteté minimale {r['thresholds']['quality']['blur_bad']}, contraste minimal "
        f"{r['thresholds']['quality']['contrast_low']}",
        "",
        "## Classification (jeu de TEST, images propres, organismes connus)",
        "",
        f"- Exactitude top-1 : {cs['top1_accuracy']:.1%} — top-3 : {cs['top3_accuracy']:.1%} (n = {cs['n']})",
        "",
        "| Organisme | Précision | Rappel | F1 | n |",
        "|---|---|---|---|---|",
        *[f"| {k} | {v['precision']:.2f} | {v['recall']:.2f} | {v['f1']:.2f} | {v['support']} |"
          for k, v in cs["per_class"].items()],
        "",
        "### Matrice de confusion (vrai → prédit)",
        "",
        *[f"- {t} → " + ", ".join(f"{p} : {n}" for p, n in row.items()) for t, row in cs["confusion_matrix"].items()],
        "",
        "## Décision avec abstention (jeu de TEST)",
        "",
        f"- Images propres connues : couverture {r['selective_known_clean']['coverage']:.1%}, exactitude des "
        f"propositions {r['selective_known_clean']['accuracy_when_proposed']}, propositions erronées "
        f"{r['selective_known_clean']['wrong_proposals']} — {r['selective_known_clean']['decisions']}",
        f"- Organismes inconnus / artefacts : taux d'abstention {r['unknown']['abstention_rate']} "
        f"(n = {r['unknown']['n']}) — {r['unknown']['by_type']}",
        *[f"- Images dégradées « {k} » : {v['decisions']} ; propositions erronées : {v['wrong_proposals']}"
          for k, v in r["degraded"].items()],
        "",
        "## Limites",
        "",
        *[f"- {x}" for x in r["limits"]],
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    main()
