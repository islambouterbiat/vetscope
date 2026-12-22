"""Cœur de la méthode : recherche par similarité + décision calibrée avec abstention.

Méthode (voir docs/STRATEGIE_IA.md) :

1. Chaque image de référence VALIDÉE est représentée par un vecteur de
   caractéristiques (couleur, détails colorés, texture, forme), standardisées et
   normalisées par groupe. La similarité globale est la moyenne pondérée des
   similarités par groupe, ce qui rend chaque correspondance explicable.
2. Pour une image importée, on calcule la similarité avec toutes les références
   compatibles avec le type de prélèvement, puis un score par organisme
   (moyenne des k meilleures similarités de cet organisme).
3. SIMILARITÉ ≠ CONFIANCE. La confiance est une probabilité « que la proposition
   n°1 soit correcte », estimée par une régression logistique ajustée sur un jeu
   de VALIDATION séparé (score n°1, écart avec le n°2, plus proche voisin).
4. Abstention : hors domaine si le plus proche voisin est moins similaire que ce
   qu'on observe pour 98 % des images connues de validation ; incertain si la
   confiance est sous le seuil choisi pour atteindre la précision cible sur la
   validation ; qualité insuffisante si l'image est trop dégradée.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

TOP_K_PER_CLASS = 3


@dataclass
class RefMeta:
    image_id: int
    organism_id: int
    species_code: str | None = None
    sample_type_code: str | None = None


class ReferenceIndex:
    """Index de recherche.

    Transformation : standardisation (moyenne / écart-type de la bibliothèque), puis
    normalisation de chaque groupe de caractéristiques et pondération du groupe par
    √w_g (Σ w_g = 1). La similarité cosinus globale vaut alors exactement
    Σ w_g × similarité_g : chaque correspondance s'explique groupe par groupe.
    """

    def __init__(self, raw: np.ndarray, metas: list[RefMeta], groups: dict[str, tuple[int, int]],
                 group_weights: dict[str, float] | None = None):
        self.metas = metas
        self.groups = groups
        w = {g: (group_weights or {}).get(g, 1.0) for g in groups}
        tot = sum(w.values())
        self.group_weights = {g: v / tot for g, v in w.items()}
        self.labels = np.array([m.organism_id for m in metas], dtype=np.int64)
        self.image_ids = np.array([m.image_id for m in metas], dtype=np.int64)
        dim = raw.shape[1] if raw.ndim == 2 else 1
        self.mu = raw.mean(0) if len(raw) else np.zeros(dim)
        sd = raw.std(0) if len(raw) else np.ones(dim)
        self.sigma = np.where(sd < 1e-4, 1.0, sd)
        self.matrix = self.transform(raw) if len(raw) else np.zeros((0, dim))

    def __len__(self) -> int:
        return len(self.metas)

    def transform(self, raw: np.ndarray) -> np.ndarray:
        """Sortie : (N, D) de norme 1."""
        z = np.clip((np.atleast_2d(raw).astype(np.float64) - self.mu) / self.sigma, -6, 6)
        out = np.zeros_like(z)
        for name, (a, b) in self.groups.items():
            seg = z[:, a:b]
            n = np.linalg.norm(seg, axis=1, keepdims=True)
            out[:, a:b] = seg / np.where(n < 1e-9, 1, n) * math.sqrt(self.group_weights[name])
        return out

    def search(self, raw_query: np.ndarray, allowed_organisms: set[int] | None = None) -> dict:
        """Renvoie les scores par organisme et les détails nécessaires à l'explication."""
        if len(self) == 0:
            return {"classes": [], "nn1": 0.0}
        q = self.transform(raw_query)[0]
        sims = self.matrix @ q
        mask = np.ones(len(sims), bool)
        if allowed_organisms is not None:
            mask = np.isin(self.labels, list(allowed_organisms))
        if not mask.any():
            return {"classes": [], "nn1": 0.0}
        classes = []
        for org in np.unique(self.labels[mask]):
            idx = np.where(mask & (self.labels == org))[0]
            order = idx[np.argsort(-sims[idx])]
            top = order[:TOP_K_PER_CLASS]
            best = order[0]
            group_sims = {}
            for name, (a, b) in self.groups.items():
                # cosinus intra-groupe (on retire la pondération √w de chaque côté)
                group_sims[name] = float(self.matrix[best, a:b] @ q[a:b] / self.group_weights[name])
            classes.append({
                "organism_id": int(org),
                "score": float(sims[top].mean()),
                "best_similarity": float(sims[best]),
                "best_image_ids": [int(self.image_ids[i]) for i in order[:3]],
                "best_image_similarities": [float(sims[i]) for i in order[:3]],
                "group_similarities": group_sims,
            })
        classes.sort(key=lambda c: -c["score"])
        return {"classes": classes, "nn1": float(sims[mask].max())}


def aggregate_searches(searches: list[dict]) -> dict:
    """Combine les résultats de plusieurs images d'une même analyse (moyenne des scores)."""
    searches = [s for s in searches if s["classes"]]
    if not searches:
        return {"classes": [], "nn1": 0.0}
    if len(searches) == 1:
        return searches[0]
    acc: dict[int, dict] = {}
    for s in searches:
        for c in s["classes"]:
            e = acc.setdefault(c["organism_id"], {"items": []})
            e["items"].append(c)
    classes = []
    n = len(searches)
    for org, e in acc.items():
        items = e["items"]
        best = max(items, key=lambda c: c["best_similarity"])
        classes.append({
            **best,
            # une classe absente d'une image compte pour 0 (pénalise l'incohérence)
            "score": float(sum(c["score"] for c in items) / n),
        })
    classes.sort(key=lambda c: -c["score"])
    return {"classes": classes, "nn1": float(np.mean([s["nn1"] for s in searches]))}


def confidence_features(search: dict) -> np.ndarray:
    cl = search["classes"]
    s1 = cl[0]["score"] if cl else 0.0
    s2 = cl[1]["score"] if len(cl) > 1 else 0.0
    return np.array([s1, s1 - s2, search["nn1"]], dtype=np.float64)


# ------------------------------------------------------------------ calibration
@dataclass
class Calibration:
    embedder_version: str
    coef: list[float]
    intercept: float
    tau_ood: float  # en dessous : hors domaine
    t_accept: float  # confiance minimale pour proposer une correspondance
    t_high: float  # confiance « élevée »
    target_precision: float = 0.95
    quality_thresholds: dict = field(default_factory=dict)
    model_version: str = ""
    created_at: str = ""
    dataset: dict = field(default_factory=dict)
    validation_summary: dict = field(default_factory=dict)

    def probability(self, feats: np.ndarray) -> float:
        z = float(np.dot(self.coef, feats) + self.intercept)
        return 1.0 / (1.0 + math.exp(-z))

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.__dict__, indent=2, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "Calibration | None":
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(**data)


def decide(search: dict, quality_levels: list[str], calib: Calibration | None) -> dict:
    """Décision finale prudente. Ne force jamais une réponse."""
    if not search["classes"]:
        return {"decision": "no_reference", "confidence": None, "confidence_level": "none",
                "reasons": ["Aucune référence validée n'est disponible pour ce type de prélèvement."]}
    feats = confidence_features(search)
    reasons: list[str] = []
    if calib is None:
        return {"decision": "uncertain", "confidence": None, "confidence_level": "not_evaluated",
                "reasons": ["Le modèle n'a pas encore été évalué et calibré sur un jeu de validation : "
                            "aucune confiance ne peut être annoncée."]}
    p = calib.probability(feats)
    if quality_levels and all(q == "insufficient" for q in quality_levels):
        decision = "poor_quality"
        reasons.append("Qualité d'image insuffisante : le résultat n'est pas exploitable en l'état.")
    elif feats[2] < calib.tau_ood:
        decision = "out_of_domain"
        reasons.append("L'image est trop différente de toutes les références connues "
                       "(hors du domaine couvert par la bibliothèque).")
    elif p >= calib.t_accept:
        decision = "match"
    else:
        decision = "uncertain"
        if feats[1] < 0.03:
            reasons.append("Plusieurs organismes obtiennent des scores très proches.")
        else:
            reasons.append("La confiance estimée est inférieure au seuil validé.")
    if decision != "match":
        level = "low"
    elif p >= calib.t_high:
        level = "high"
    else:
        level = "moderate"
    return {"decision": decision, "confidence": round(p, 4), "confidence_level": level,
            "reasons": reasons, "features": {"top1_score": round(float(feats[0]), 4),
                                             "margin": round(float(feats[1]), 4),
                                             "nearest_similarity": round(float(feats[2]), 4)}}
