"""Intégration du moteur IA avec la base de données."""
from __future__ import annotations

import threading
from datetime import datetime, timezone

import numpy as np
from PIL import Image
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Organism, ReferenceImage, SheetStatus
from ..settings_store import get_setting
from .core import Calibration, RefMeta, ReferenceIndex, aggregate_searches, decide
from .embedder import from_bytes, get_embedder, to_bytes
from .quality import assess_quality

DISCLAIMER = (
    "Aide à l'identification uniquement : ce résultat ne constitue pas un diagnostic. "
    "Il doit être confirmé par l'examen approprié et/ou par un expert."
)


def embedder():
    return get_embedder(get_settings().embedder)


def calibration_path():
    return get_settings().model_dir / "calibration.json"


class IndexManager:
    """Index en mémoire des images de référence, reconstruit à chaque modification
    de la bibliothèque (adapté à quelques dizaines de milliers d'images)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._index: ReferenceIndex | None = None
        self._key: tuple | None = None
        self._calib: Calibration | None = None
        self._calib_mtime: float | None = None

    def invalidate(self) -> None:
        with self._lock:
            self._index = None

    def calibration(self) -> Calibration | None:
        p = calibration_path()
        mtime = p.stat().st_mtime if p.exists() else None
        if mtime != self._calib_mtime:
            self._calib = Calibration.load(p)
            self._calib_mtime = mtime
        if self._calib and self._calib.embedder_version != embedder().version:
            return None  # calibration faite pour un autre moteur : invalide
        return self._calib

    def get(self, db: Session) -> ReferenceIndex:
        include_unvalidated = bool(get_setting(db, "include_unvalidated_references"))
        key = (include_unvalidated,)
        with self._lock:
            if self._index is not None and self._key == key:
                return self._index
            statuses = [SheetStatus.validated]
            if include_unvalidated:
                statuses += [SheetStatus.pending_review, SheetStatus.draft]
            emb = embedder()
            rows = (
                db.query(ReferenceImage)
                .join(Organism)
                .filter(Organism.status.in_(statuses), ReferenceImage.is_active.is_(True))
                .all()
            )
            vecs, metas = [], []
            for r in rows:
                if r.embedding is None or r.embedder_version != emb.version:
                    continue
                vecs.append(from_bytes(r.embedding))
                metas.append(RefMeta(r.id, r.organism_id, r.species_code, r.sample_type_code))
            raw = np.stack(vecs) if vecs else np.zeros((0, emb.dim), np.float32)
            self._index = ReferenceIndex(raw, metas, emb.groups, emb.group_weights)
            self._key = key
            return self._index


index_manager = IndexManager()


def compute_reference_embedding(db: Session, ref: ReferenceImage, img: Image.Image) -> None:
    emb = embedder()
    ref.embedding = to_bytes(emb.embed(img))
    ref.embedder_version = emb.version
    ref.quality = assess_quality(img)


def reindex_all(db: Session, load_image) -> int:
    """Recalcule toutes les caractéristiques (ex. après changement de moteur)."""
    n = 0
    for ref in db.query(ReferenceImage).all():
        compute_reference_embedding(db, ref, load_image(ref.storage_key))
        n += 1
    db.commit()
    index_manager.invalidate()
    return n


def model_version() -> str:
    calib = index_manager.calibration()
    emb = embedder()
    return calib.model_version if calib and calib.model_version else f"{emb.version}+non-calibré"


def analyze_images(
    db: Session,
    images: list[Image.Image],
    species_code: str,
    sample_type_code: str,
) -> tuple[dict, list[dict]]:
    """Analyse un lot d'images. Renvoie (résultat global, résultats par image)."""
    emb = embedder()
    calib = index_manager.calibration()
    index = index_manager.get(db)
    qthr = calib.quality_thresholds if calib else None

    organisms = {o.id: o for o in db.query(Organism).all()}
    allowed = {
        oid for oid, o in organisms.items()
        if any(st.code == sample_type_code for st in o.sample_types)
    }

    per_image, searches, qlevels, embeddings = [], [], [], []
    for img in images:
        q = assess_quality(img, qthr)
        v = emb.embed(img)
        s = index.search(v, allowed)
        per_image.append({"quality": q, "top": [
            {"organism_id": c["organism_id"], "similarity": round(max(0.0, c["score"]) * 100, 1)}
            for c in s["classes"][:3]
        ]})
        embeddings.append(v)
        qlevels.append(q["level"])
        # les images inexploitables ne participent pas à l'agrégation si d'autres sont meilleures
        searches.append((q["level"], s))
    usable = [s for lvl, s in searches if lvl != "insufficient"] or [s for _, s in searches]
    agg = aggregate_searches(usable)
    dec = decide(agg, qlevels, calib)

    top_k = int(get_setting(db, "top_k_candidates") or 3)
    candidates = []
    for rank, c in enumerate(agg["classes"][:top_k], start=1):
        o = organisms[c["organism_id"]]
        species_codes = [s.code for s in o.species]
        candidates.append({
            "rank": rank,
            "organism_id": o.id,
            "scientific_name": o.scientific_name,
            "common_name": o.common_name,
            "category": o.category.value,
            "group_name": o.group_name,
            "sheet_status": o.status.value,
            "unvalidated_reference": o.status != SheetStatus.validated,
            "similarity": round(max(0.0, c["score"]) * 100, 1),
            "best_similarity": round(max(0.0, c["best_similarity"]) * 100, 1),
            "group_similarities": {k: round(max(0.0, v) * 100, 1) for k, v in c["group_similarities"].items()},
            "reference_image_ids": c["best_image_ids"],
            "reference_image_similarities": [round(max(0.0, x) * 100, 1) for x in c["best_image_similarities"]],
            "species_compatible": species_code in species_codes,
            "species": species_codes,
            "morphology_features": o.morphology_features or [],
            "size_range": o.size_range,
            "preparation_techniques": o.preparation_techniques,
            "staining": o.staining,
            "differentials": o.differentials,
            "confirmation_methods": o.confirmation_methods,
        })

    factors = _influencing_factors(per_image, candidates, dec, len(index), len(allowed))
    is_demo = db.query(ReferenceImage).filter(ReferenceImage.is_synthetic.is_(True)).first() is not None
    result = {
        "decision": dec["decision"],
        "confidence": dec["confidence"],
        "confidence_level": dec["confidence_level"],
        "reasons": dec["reasons"],
        "features": dec.get("features"),
        "candidates": candidates,
        "influencing_factors": factors,
        "calibrated": calib is not None,
        "calibration": {
            "target_precision": calib.target_precision,
            "t_accept": calib.t_accept,
            "created_at": calib.created_at,
            "dataset": calib.dataset.get("description"),
        } if calib else None,
        "model_version": model_version(),
        "embedder": emb.version,
        "reference_count": len(index),
        "library_contains_synthetic": is_demo,
        "analyzed_at": datetime.now(timezone.utc).isoformat(),
        "disclaimer": DISCLAIMER,
    }
    for pi, v in zip(per_image, embeddings):
        pi["embedding"] = to_bytes(v)
    return result, per_image


def _influencing_factors(per_image, candidates, dec, n_refs, n_allowed) -> list[dict]:
    f: list[dict] = []
    for i, pi in enumerate(per_image, start=1):
        for issue in pi["quality"]["issues"]:
            f.append({"kind": "quality", "impact": "negative", "text": f"Image {i} : {issue['message']}"})
    if candidates:
        c1 = candidates[0]
        gs = c1["group_similarities"]
        if gs:
            best_g = max(gs, key=gs.get)
            worst_g = min(gs, key=gs.get)
            f.append({"kind": "similarity", "impact": "positive",
                      "text": f"Critère le plus concordant avec {c1['scientific_name']} : {best_g} ({gs[best_g]:.0f} %)."})
            if gs[worst_g] < 60:
                f.append({"kind": "similarity", "impact": "negative",
                          "text": f"Critère le moins concordant : {worst_g} ({gs[worst_g]:.0f} %)."})
        if len(candidates) > 1 and c1["similarity"] - candidates[1]["similarity"] < 3:
            f.append({"kind": "ambiguity", "impact": "negative",
                      "text": f"Écart faible entre {c1['scientific_name']} et {candidates[1]['scientific_name']}."})
        if not c1["species_compatible"]:
            f.append({"kind": "context", "impact": "negative",
                      "text": "L'espèce animale indiquée n'est pas documentée pour le premier candidat."})
        if c1["unvalidated_reference"]:
            f.append({"kind": "context", "impact": "negative",
                      "text": "Le premier candidat provient d'une fiche NON validée."})
    if len(per_image) > 1:
        tops = {pi["top"][0]["organism_id"] for pi in per_image if pi["top"]}
        if len(tops) > 1:
            f.append({"kind": "consistency", "impact": "negative",
                      "text": "Les images de l'analyse ne désignent pas toutes le même organisme."})
        else:
            f.append({"kind": "consistency", "impact": "positive",
                      "text": "Toutes les images désignent le même premier candidat."})
    f.append({"kind": "library", "impact": "neutral",
              "text": f"Comparaison effectuée avec {n_refs} images de référence ({n_allowed} organismes compatibles avec le prélèvement)."})
    return f
