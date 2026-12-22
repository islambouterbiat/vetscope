"""Contrôle de qualité d'une image microscopique.

Mesures simples, rapides et explicables :
* résolution ;
* netteté (variance du Laplacien, mesurée à échelle fixe) ;
* exposition (luminosité moyenne, pixels saturés) ;
* contraste.

Les seuils par défaut sont prudents ; ils peuvent être ajustés à partir du jeu de
validation (voir `scripts/evaluate.py`) et stockés dans `calibration.json`.
"""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image

DEFAULT_THRESHOLDS = {
    "blur_bad": 25.0,  # en dessous : image trop floue
    "blur_warn": 60.0,
    "dark": 35.0,
    "bright": 235.0,
    "saturated_frac": 0.35,
    "contrast_low": 10.0,
    "min_side": 256,
}


def measure(img: Image.Image) -> dict:
    rgb = np.asarray(img.convert("RGB"))
    h, w = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    # Échelle fixe pour rendre la netteté comparable entre résolutions.
    scale = 512 / max(h, w)
    g = cv2.resize(gray, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    return {
        "width": w,
        "height": h,
        "sharpness": round(float(cv2.Laplacian(g, cv2.CV_64F).var()), 1),
        "brightness": round(float(g.mean()), 1),
        "contrast": round(float(g.std()), 1),
        "saturated_fraction": round(float(((g >= 250) | (g <= 5)).mean()), 3),
    }


def judge(m: dict, thresholds: dict | None = None) -> dict:
    t = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    w, h = m["width"], m["height"]
    blur, brightness, contrast, saturated = m["sharpness"], m["brightness"], m["contrast"], m["saturated_fraction"]
    issues: list[dict] = []
    score = 100.0
    if min(h, w) < t["min_side"]:
        issues.append({"code": "low_resolution", "severity": "bad",
                       "message": f"Résolution faible ({w}×{h} px)."})
        score -= 40
    if blur < t["blur_bad"]:
        issues.append({"code": "blurry", "severity": "bad",
                       "message": "Image très floue : la mise au point semble insuffisante."})
        score -= 55
    elif blur < t["blur_warn"]:
        issues.append({"code": "slightly_blurry", "severity": "warn",
                       "message": "Netteté moyenne : vérifier la mise au point."})
        score -= 20
    if brightness < t["dark"]:
        issues.append({"code": "dark", "severity": "warn", "message": "Image sombre (éclairage insuffisant)."})
        score -= 20
    elif brightness > t["bright"]:
        issues.append({"code": "bright", "severity": "warn", "message": "Image surexposée."})
        score -= 20
    if saturated > t["saturated_frac"]:
        issues.append({"code": "saturated", "severity": "warn",
                       "message": "Beaucoup de pixels saturés (trop clairs ou trop sombres)."})
        score -= 15
    if contrast < t["contrast_low"]:
        issues.append({"code": "low_contrast", "severity": "bad",
                       "message": "Contraste très faible : peu de détails visibles."})
        score -= 35
    score = max(0.0, min(100.0, score))
    if any(i["severity"] == "bad" for i in issues):
        level = "insufficient"
    elif issues:
        level = "acceptable"
    else:
        level = "good"
    return {"score": round(score), "level": level, "issues": issues, "metrics": m}


def assess_quality(img: Image.Image, thresholds: dict | None = None) -> dict:
    """Mesure puis juge la qualité. Renvoie score (0-100), niveau
    (good | acceptable | insufficient), problèmes détectés et mesures."""
    return judge(measure(img), thresholds)
