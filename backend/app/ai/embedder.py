"""Extraction de caractéristiques visuelles (« embeddings »).

Deux moteurs interchangeables :

* `HandcraftedEmbedder` (« hc-v1 », par défaut) : descripteurs classiques et
  explicables — couleur, texture (LBP multi-échelle + filtres de Gabor) et forme
  des objets segmentés (circularité, élongation, solidité, moments de Hu…).
  Aucune dépendance lourde, fonctionne sur un petit serveur sans GPU, et invariant
  à la rotation (les organismes apparaissent dans toutes les orientations).

* `ResNetEmbedder` (« resnet50-v1 », optionnel) : réseau convolutif pré-entraîné
  (PyTorch / torchvision), plus robuste sur des images réelles variées. Nécessite
  `pip install -r requirements-ml.txt`. Recommandé dès que la bibliothèque
  contient des images réelles en nombre suffisant.

Chaque moteur renvoie un vecteur brut et la description de ses « groupes » de
caractéristiques, ce qui permet d'expliquer une correspondance groupe par groupe.
"""
from __future__ import annotations

from functools import lru_cache

import cv2
import numpy as np
from PIL import Image

SIZE = 256


def _uniform_lbp_table() -> np.ndarray:
    table = np.zeros(256, dtype=np.int32)
    nxt = 0
    for code in range(256):
        bits = [(code >> i) & 1 for i in range(8)]
        transitions = sum(bits[i] != bits[(i + 1) % 8] for i in range(8))
        if transitions <= 2:
            table[code] = nxt
            nxt += 1
        else:
            table[code] = -1
    table[table == -1] = nxt  # bin « non uniforme »
    return table  # 59 bins


_LBP_TABLE = _uniform_lbp_table()


def _lbp_hist(gray: np.ndarray, radius: int) -> np.ndarray:
    g = gray.astype(np.int16)
    c = g[radius:-radius, radius:-radius]
    h, w = c.shape
    offsets = [(-radius, -radius), (-radius, 0), (-radius, radius), (0, radius),
               (radius, radius), (radius, 0), (radius, -radius), (0, -radius)]
    code = np.zeros_like(c, dtype=np.int32)
    for i, (dy, dx) in enumerate(offsets):
        nb = g[radius + dy: radius + dy + h, radius + dx: radius + dx + w]
        code |= ((nb >= c).astype(np.int32) << i)
    u = _LBP_TABLE[code]
    hist = np.bincount(u.ravel(), minlength=59).astype(np.float32)
    return hist / max(1.0, hist.sum())


@lru_cache
def _gabor_bank():
    kernels = []
    for lam in (4.0, 8.0, 16.0):
        for theta in np.arange(0, np.pi, np.pi / 4):
            k = cv2.getGaborKernel((21, 21), lam * 0.56, theta, lam, 0.5, 0, ktype=cv2.CV_32F)
            kernels.append(k / np.abs(k).sum())
    return kernels


def _distance_map(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Distance couleur (Lab) de chaque pixel au fond estimé (flou très large)."""
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    bg = cv2.GaussianBlur(lab, (0, 0), 40)
    return cv2.GaussianBlur(np.linalg.norm(lab - bg, axis=2), (0, 0), 1.0), lab


def _salient_color(rgb: np.ndarray) -> np.ndarray:
    """Couleur des détails les plus contrastés (3 % des pixels les plus éloignés du
    fond) : capte les petites structures colorées (inclusions, coques, levures)
    que la couleur globale, dominée par le fond, ne voit pas."""
    dist, lab = _distance_map(rgb)
    thr = max(10.0, float(np.percentile(dist, 97)))
    sel = dist >= thr
    if sel.sum() < 20:
        return np.zeros(38, np.float32)
    px = lab[sel]
    a = np.clip((px[:, 1] - 80) / 96 * 6, 0, 5.999).astype(int)  # a* 80..176 → 6 classes
    b = np.clip((px[:, 2] - 80) / 96 * 6, 0, 5.999).astype(int)
    ab = np.bincount(a * 6 + b, minlength=36).astype(np.float32)
    ab /= ab.sum()
    lum = np.array([px[:, 0].mean() / 255, px[:, 0].std() / 128])
    return np.concatenate([ab * 2, lum]).astype(np.float32)


def _segment(rgb: np.ndarray) -> np.ndarray:
    """Segmentation des objets : distance couleur au fond, seuil d'Otsu, morphologie."""
    dist, _ = _distance_map(rgb)
    d8 = np.clip(dist * 4, 0, 255).astype(np.uint8)
    otsu, _ = cv2.threshold(d8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask = (d8 > max(otsu, 32)).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    # remplissage des trous (paroi d'œuf → objet plein)
    ff = mask.copy()
    hh, ww = ff.shape
    cv2.floodFill(ff, np.zeros((hh + 2, ww + 2), np.uint8), (0, 0), 255)
    return mask | cv2.bitwise_not(ff)


def _hist(values, weights, bins, rng):
    if len(values) == 0:
        return np.zeros(bins, np.float32)
    h = np.histogram(np.clip(values, rng[0], rng[1] - 1e-6), bins=bins, range=rng, weights=weights)[0]
    return (h / max(1e-6, h.sum())).astype(np.float32)


def _shape_features(mask: np.ndarray, gray: np.ndarray) -> np.ndarray:
    """Forme et taille des objets segmentés (invariantes à la rotation)."""
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    side = mask.shape[0]
    contours = [c for c in contours if cv2.contourArea(c) > 20]
    if contours:  # on ignore les poussières très petites devant l'objet principal
        amax = max(cv2.contourArea(c) for c in contours)
        contours = [c for c in contours if cv2.contourArea(c) >= 0.05 * amax]
    feats_per_obj, diam, elongs, circs, areas = [], [], [], [], []
    for c in sorted(contours, key=cv2.contourArea, reverse=True)[:40]:
        area = cv2.contourArea(c)
        perim = cv2.arcLength(c, True) + 1e-6
        hull = cv2.convexHull(c)
        solidity = area / (cv2.contourArea(hull) + 1e-6)
        circularity = min(1.0, 4 * np.pi * area / perim**2)
        (_, _), (rw, rh), _ = cv2.minAreaRect(c)
        elong = max(rw, rh) / (min(rw, rh) + 1e-6)
        d = np.sqrt(4 * area / np.pi) / side  # diamètre équivalent relatif
        diam.append(np.log2(d * 64))
        elongs.append(np.log(elong))
        circs.append(circularity)
        areas.append(area)
        if len(feats_per_obj) < 8:
            m = cv2.moments(c)
            hu = cv2.HuMoments(m).ravel()[:4]
            hu = -np.sign(hu) * np.log10(np.abs(hu) + 1e-12)
            obj_mask = np.zeros_like(mask)
            cv2.drawContours(obj_mask, [c], -1, 255, -1)
            inside = gray[obj_mask > 0]
            feats_per_obj.append([
                d * 4, circularity, solidity, np.log(elong), *(hu / 10.0),
                inside.mean() / 255 if inside.size else 0, inside.std() / 255 if inside.size else 0,
            ])
    n = len(contours)
    if not feats_per_obj:
        largest = mean = np.zeros(10)
    else:
        arr = np.array(feats_per_obj)
        largest, mean = arr[0], arr.mean(axis=0)
    w = np.array(areas) if areas else None
    size_h = _hist(np.array(diam), w, 8, (0.0, 6.0))  # 1/64 à 1 fois le champ
    elong_h = _hist(np.array(elongs), w, 5, (0.0, 2.0))
    circ_h = _hist(np.array(circs), w, 5, (0.0, 1.0))
    coverage = mask.mean() / 255
    return np.concatenate([largest, mean, [np.log1p(n) / 3, coverage], size_h * 2, elong_h, circ_h]).astype(np.float32)


class HandcraftedEmbedder:
    version = "hc-v3"
    groups = {"couleur": (0, 38), "détails colorés": (38, 76), "texture": (76, 205), "forme": (205, 245)}
    dim = 245
    # La couleur globale est dominée par le fond de préparation (identique pour
    # tous les organismes d'un même prélèvement) : poids réduit. Choisi sur la
    # validation, jamais sur le test.
    group_weights = {"couleur": 0.15, "détails colorés": 0.25, "texture": 0.25, "forme": 0.35}

    def embed(self, img: Image.Image) -> np.ndarray:
        rgb = np.asarray(img.convert("RGB").resize((SIZE, SIZE), Image.BILINEAR))
        hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
        lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).reshape(-1, 3).astype(np.float32)
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

        # --- couleur (38)
        hue_w = hsv[..., 1].astype(np.float32).ravel() / 255.0
        h_hist = np.bincount(
            (hsv[..., 0].ravel().astype(np.int32) * 16 // 180), weights=hue_w, minlength=16
        )[:16]
        h_hist = h_hist / max(1e-6, h_hist.sum())
        s_hist = np.histogram(hsv[..., 1], bins=8, range=(0, 256))[0].astype(np.float32)
        v_hist = np.histogram(hsv[..., 2], bins=8, range=(0, 256))[0].astype(np.float32)
        s_hist /= s_hist.sum()
        v_hist /= v_hist.sum()
        lab_stats = np.concatenate([lab.mean(0) / 255, lab.std(0) / 128])
        color = np.concatenate([h_hist, s_hist, v_hist, lab_stats])
        salient = _salient_color(rgb)  # (38)

        # --- texture (129) : LBP rayon 1 et 3 + Gabor (moyenne/écart-type)
        g_eq = cv2.equalizeHist(gray)
        lbp = np.concatenate([_lbp_hist(g_eq, 1), _lbp_hist(g_eq, 3)])  # 118
        gf = g_eq.astype(np.float32) / 255
        gab = []
        resp = [np.abs(cv2.filter2D(gf, cv2.CV_32F, k)) for k in _gabor_bank()]
        # invariance à la rotation : on agrège les orientations pour chaque échelle
        for s in range(3):
            r = np.stack(resp[s * 4:(s + 1) * 4])
            gab += [r.mean(), r.std(), r.max(0).mean()]
        gmag = np.hypot(cv2.Sobel(gf, cv2.CV_32F, 1, 0), cv2.Sobel(gf, cv2.CV_32F, 0, 1))
        texture = np.concatenate([lbp, np.array(gab) * 10, [gmag.mean(), (gmag > 0.25).mean()]])

        # --- forme (40)
        shape = _shape_features(_segment(rgb), gray)

        v = np.concatenate([color, salient, texture, shape]).astype(np.float32)
        assert v.shape[0] == self.dim, v.shape
        return v


class ResNetEmbedder:  # pragma: no cover - dépend de torch
    version = "resnet50-v1"
    dim = 2048
    groups = {"apparence globale (CNN)": (0, 2048)}
    group_weights = None

    def __init__(self):
        import torch
        import torchvision

        weights = torchvision.models.ResNet50_Weights.IMAGENET1K_V2
        model = torchvision.models.resnet50(weights=weights)
        model.fc = torch.nn.Identity()
        model.eval()
        self.model = model
        self.tf = weights.transforms()
        self.torch = torch

    def embed(self, img: Image.Image) -> np.ndarray:
        x = self.tf(img.convert("RGB")).unsqueeze(0)
        with self.torch.no_grad():
            # moyenne sur 4 rotations : invariance à l'orientation
            feats = [self.model(self.torch.rot90(x, k, dims=(2, 3))) for k in range(4)]
        return self.torch.stack(feats).mean(0).squeeze(0).numpy().astype(np.float32)


@lru_cache
def get_embedder(name: str = "handcrafted"):
    if name == "resnet50":
        return ResNetEmbedder()
    return HandcraftedEmbedder()


def to_bytes(v: np.ndarray) -> bytes:
    return v.astype(np.float32).tobytes()


def from_bytes(b: bytes) -> np.ndarray:
    return np.frombuffer(b, dtype=np.float32)
