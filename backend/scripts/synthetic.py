"""Générateur d'images microscopiques SYNTHÉTIQUES (démonstration et tests).

⚠️ Ces images sont dessinées par programme. Elles servent uniquement à démontrer
la chaîne complète (import → comparaison → résultats → évaluation) sans utiliser
d'images dont les droits ne sont pas acquis. Elles NE remplacent PAS des images
réelles vérifiées et ne doivent jamais servir de référence diagnostique.

Chaque « groupe de provenance » simule un microscope / une préparation différents
(teinte, éclairage, grossissement, netteté, bruit), afin de tester la séparation
correcte entraînement / validation / test par groupe.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np

SIZE = 384


@dataclass
class Scope:
    tint: np.ndarray  # multiplicateur RVB
    vignette: float
    grad_angle: float
    scale: float
    blur: float
    noise: float
    gamma: float


def random_scope(rng: np.random.Generator) -> Scope:
    return Scope(
        tint=np.array([rng.uniform(0.9, 1.08), rng.uniform(0.92, 1.05), rng.uniform(0.88, 1.1)]),
        vignette=rng.uniform(0.0, 0.25),
        grad_angle=rng.uniform(0, 2 * np.pi),
        scale=rng.uniform(0.8, 1.2),
        blur=rng.uniform(0.0, 1.0),
        noise=rng.uniform(1.5, 5.0),
        gamma=rng.uniform(0.9, 1.12),
    )


# ------------------------------------------------------------------ utilitaires
def _canvas(color, rng, jitter=3):
    bg = np.ones((SIZE, SIZE, 3), np.float32) * np.array(color, np.float32)
    low = cv2.resize(rng.normal(0, jitter, (12, 12, 3)).astype(np.float32), (SIZE, SIZE),
                     interpolation=cv2.INTER_CUBIC)
    return bg + low


def _blend(bg, color_img, alpha):
    a = np.clip(alpha, 0, 1)[..., None]
    return bg * (1 - a) + color_img * a


def _paste(bg, sprite, alpha, cx, cy, angle, scale):
    h, w = alpha.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, scale)
    m[0, 2] += cx - w / 2
    m[1, 2] += cy - h / 2
    sp = cv2.warpAffine(sprite, m, (SIZE, SIZE), flags=cv2.INTER_LINEAR, borderValue=0)
    al = cv2.warpAffine(alpha, m, (SIZE, SIZE), flags=cv2.INTER_LINEAR, borderValue=0)
    return _blend(bg, sp, al)


def _soft(alpha, k=1.2):
    return cv2.GaussianBlur(alpha, (0, 0), k)


def _debris(bg, rng, n=12, color=(120, 100, 70)):
    for _ in range(n):
        pts = rng.integers(0, SIZE, 2)
        r = rng.integers(2, 7)
        poly = np.array([[pts[0] + r * math.cos(t) * rng.uniform(0.5, 1.5),
                          pts[1] + r * math.sin(t) * rng.uniform(0.5, 1.5)]
                         for t in np.linspace(0, 2 * np.pi, 7)], np.int32)
        a = np.zeros((SIZE, SIZE), np.float32)
        cv2.fillPoly(a, [poly], 1.0)
        c = np.array(color) * rng.uniform(0.7, 1.2)
        bg = _blend(bg, np.ones_like(bg) * c, _soft(a) * rng.uniform(0.3, 0.8))
    for _ in range(rng.integers(0, 4)):  # fibres végétales
        p0 = rng.integers(0, SIZE, 2)
        ang = rng.uniform(0, np.pi)
        ln = rng.integers(40, 160)
        p1 = (p0 + ln * np.array([math.cos(ang), math.sin(ang)])).astype(int)
        a = np.zeros((SIZE, SIZE), np.float32)
        cv2.line(a, tuple(int(x) for x in p0), tuple(int(x) for x in p1), 1.0, int(rng.integers(3, 8)))
        bg = _blend(bg, np.ones_like(bg) * np.array((150, 140, 90)), _soft(a) * 0.45)
    return bg


def _feces_bg(rng):
    bg = _canvas((222, 218, 200), rng)
    return _debris(bg, rng, n=int(rng.integers(6, 18)))


def _blood_bg(rng, n=170):
    bg = _canvas((238, 222, 224), rng, 2)
    cells = []
    tries = 0
    while len(cells) < n and tries < 4000:
        tries += 1
        x, y = rng.uniform(0, SIZE, 2)
        r = rng.uniform(12, 15.5)
        if all((x - a) ** 2 + (y - b) ** 2 > (r + c - 4) ** 2 for a, b, c in cells):
            cells.append((x, y, r))
    for x, y, r in cells:
        a = np.zeros((SIZE, SIZE), np.float32)
        cv2.circle(a, (int(x), int(y)), int(r), 1.0, -1, cv2.LINE_AA)
        bg = _blend(bg, np.ones_like(bg) * np.array((214, 148, 152)), _soft(a, 0.8) * 0.85)
        c = np.zeros((SIZE, SIZE), np.float32)
        cv2.circle(c, (int(x), int(y)), int(r * 0.45), 1.0, -1, cv2.LINE_AA)
        bg = _blend(bg, np.ones_like(bg) * np.array((236, 200, 204)), _soft(c, 2.0) * 0.6)
    if rng.random() < 0.4:  # un leucocyte
        x, y = rng.integers(40, SIZE - 40, 2)
        a = np.zeros((SIZE, SIZE), np.float32)
        cv2.circle(a, (int(x), int(y)), 20, 1.0, -1, cv2.LINE_AA)
        bg = _blend(bg, np.ones_like(bg) * np.array((200, 180, 215)), _soft(a) * 0.9)
        a = np.zeros((SIZE, SIZE), np.float32)
        for k in range(3):
            cv2.circle(a, (int(x + rng.integers(-8, 8)), int(y + rng.integers(-8, 8))), 7, 1.0, -1)
        bg = _blend(bg, np.ones_like(bg) * np.array((95, 55, 135)), _soft(a) * 0.9)
    return bg, cells


def _skin_bg(rng):
    bg = _canvas((205, 200, 190), rng, 4)
    for _ in range(int(rng.integers(5, 12))):  # squames de kératine
        cx, cy = rng.uniform(0, SIZE, 2)
        r = rng.uniform(25, 70)
        poly = np.array([[cx + r * math.cos(t) * rng.uniform(0.7, 1.3), cy + r * math.sin(t) * rng.uniform(0.7, 1.3)]
                         for t in np.linspace(0, 2 * np.pi, 7)[:-1]], np.int32)
        a = np.zeros((SIZE, SIZE), np.float32)
        cv2.fillPoly(a, [poly], 1.0)
        bg = _blend(bg, np.ones_like(bg) * np.array((225, 222, 210)), _soft(a, 2) * 0.5)
        cv2.polylines(a, [poly], True, 1.0, 1)
    if rng.random() < 0.6:  # poil
        p0 = np.array([rng.uniform(0, SIZE), 0])
        p1 = np.array([rng.uniform(0, SIZE), SIZE])
        a = np.zeros((SIZE, SIZE), np.float32)
        cv2.line(a, tuple(p0.astype(int)), tuple(p1.astype(int)), 1.0, int(rng.integers(10, 18)))
        bg = _blend(bg, np.ones_like(bg) * np.array((150, 120, 80)), _soft(a) * 0.6)
    return bg


def _lpcb_bg(rng):
    return _debris(_canvas((214, 224, 240), rng, 3), rng, n=4, color=(150, 160, 200))


def _diffquik_bg(rng):
    bg = _canvas((232, 218, 232), rng, 3)
    for _ in range(int(rng.integers(4, 9))):  # kératinocytes anucléés
        cx, cy = rng.uniform(0, SIZE, 2)
        r = rng.uniform(40, 80)
        poly = np.array([[cx + r * math.cos(t) * rng.uniform(0.75, 1.25), cy + r * math.sin(t) * rng.uniform(0.75, 1.25)]
                         for t in np.linspace(0, 2 * np.pi, 7)[:-1]], np.int32)
        a = np.zeros((SIZE, SIZE), np.float32)
        cv2.fillPoly(a, [poly], 1.0)
        bg = _blend(bg, np.ones_like(bg) * np.array((185, 180, 222)), _soft(a, 2) * 0.55)
    return bg


# ------------------------------------------------------------------ organismes
def _sprite(size):
    return np.zeros((size, size, 3), np.float32), np.zeros((size, size), np.float32)


def strongyle(rng, s: Scope):
    bg = _feces_bg(rng)
    for _ in range(int(rng.integers(1, 3))):
        sp, al = _sprite(220)
        c = (110, 110)
        a_, b_ = int(rng.uniform(58, 66)), int(rng.uniform(34, 40))
        cv2.ellipse(sp, c, (a_, b_), 0, 0, 360, (226, 226, 214), -1, cv2.LINE_AA)
        cv2.ellipse(al, c, (a_, b_), 0, 0, 360, 0.5, -1, cv2.LINE_AA)
        for _ in range(int(rng.integers(10, 26))):  # morula (blastomères)
            t = rng.uniform(0, 2 * np.pi)
            rr = math.sqrt(rng.uniform(0, 1))
            x = c[0] + (a_ - 16) * rr * math.cos(t)
            y = c[1] + (b_ - 13) * rr * math.sin(t)
            r = int(rng.uniform(7, 11))
            g = rng.uniform(100, 140)
            cv2.circle(sp, (int(x), int(y)), r, (g, g + 5, g - 15), -1, cv2.LINE_AA)
            cv2.circle(al, (int(x), int(y)), r, 0.9, -1, cv2.LINE_AA)
            cv2.circle(sp, (int(x) - 2, int(y) - 2), max(2, r // 3), (g + 40, g + 45, g + 25), -1, cv2.LINE_AA)
        cv2.ellipse(sp, c, (a_, b_), 0, 0, 360, (80, 82, 70), 2, cv2.LINE_AA)
        cv2.ellipse(al, c, (a_, b_), 0, 0, 360, 0.95, 2, cv2.LINE_AA)
        bg = _paste(bg, sp, _soft(al, 0.7), *rng.uniform(110, SIZE - 110, 2), rng.uniform(0, 360), s.scale)
    return bg


def toxocara(rng, s: Scope):
    bg = _feces_bg(rng)
    for _ in range(int(rng.integers(1, 3))):
        sp, al = _sprite(200)
        c = (100, 100)
        R = int(rng.uniform(44, 50))
        cv2.ellipse(sp, c, (R, R - 4), 0, 0, 360, (140, 108, 58), -1, cv2.LINE_AA)
        cv2.ellipse(al, c, (R, R - 4), 0, 0, 360, 0.95, -1, cv2.LINE_AA)
        for _ in range(240):  # coque épaisse « alvéolée »
            t = rng.uniform(0, 2 * np.pi)
            rr = rng.uniform(R - 8, R - 1)
            cv2.circle(sp, (int(c[0] + rr * math.cos(t)), int(c[1] + (rr - 4) * math.sin(t))), 1, (95, 72, 38), -1)
        cv2.ellipse(sp, c, (R - 9, R - 13), 0, 0, 360, (88, 64, 34), -1, cv2.LINE_AA)
        mott = cv2.GaussianBlur(rng.normal(0, 18, (200, 200)).astype(np.float32), (0, 0), 3)
        inner = np.zeros((200, 200), np.float32)
        cv2.ellipse(inner, c, (R - 9, R - 13), 0, 0, 360, 1.0, -1)
        sp += (mott * inner)[..., None]
        bg = _paste(bg, sp, _soft(al, 0.8), *rng.uniform(100, SIZE - 100, 2), rng.uniform(0, 360), s.scale)
    return bg


def trichuris(rng, s: Scope):
    bg = _feces_bg(rng)
    for _ in range(int(rng.integers(1, 3))):
        sp, al = _sprite(220)
        c = (110, 110)
        a_, b_ = int(rng.uniform(54, 60)), int(rng.uniform(25, 29))
        cv2.ellipse(sp, c, (a_, b_), 0, 0, 360, (120, 86, 36), -1, cv2.LINE_AA)
        cv2.ellipse(al, c, (a_, b_), 0, 0, 360, 0.95, -1, cv2.LINE_AA)
        cv2.ellipse(sp, c, (a_ - 6, b_ - 6), 0, 0, 360, (172, 134, 62), -1, cv2.LINE_AA)
        for _ in range(160):  # contenu granuleux
            x = c[0] + rng.uniform(-a_ + 12, a_ - 12)
            y = c[1] + rng.uniform(-b_ + 9, b_ - 9)
            cv2.circle(sp, (int(x), int(y)), 1, (140, 104, 48), -1)
        for sgn in (-1, 1):  # bouchons polaires
            px = c[0] + sgn * (a_ + 2)
            cv2.ellipse(sp, (px, c[1]), (7, 10), 0, 0, 360, (225, 214, 172), -1, cv2.LINE_AA)
            cv2.ellipse(al, (px, c[1]), (7, 10), 0, 0, 360, 0.85, -1, cv2.LINE_AA)
            cv2.ellipse(sp, (px, c[1]), (7, 10), 0, 0, 360, (120, 100, 60), 1, cv2.LINE_AA)
        bg = _paste(bg, sp, _soft(al, 0.7), *rng.uniform(110, SIZE - 110, 2), rng.uniform(0, 360), s.scale)
    return bg


def eimeria(rng, s: Scope):
    bg = _feces_bg(rng)
    for _ in range(int(rng.integers(3, 8))):
        sp, al = _sprite(80)
        c = (40, 40)
        a_, b_ = int(rng.uniform(17, 23)), int(rng.uniform(13, 17))
        cv2.ellipse(sp, c, (a_, b_), 0, 0, 360, (225, 228, 212), -1, cv2.LINE_AA)
        cv2.ellipse(al, c, (a_, b_), 0, 0, 360, 0.6, -1, cv2.LINE_AA)
        cv2.circle(sp, c, int(b_ * 0.62), (158, 160, 128), -1, cv2.LINE_AA)
        cv2.circle(al, c, int(b_ * 0.62), 0.85, -1, cv2.LINE_AA)
        for _ in range(25):
            cv2.circle(sp, (c[0] + int(rng.integers(-7, 8)), c[1] + int(rng.integers(-7, 8))), 1, (125, 128, 100), -1)
        cv2.ellipse(sp, c, (a_, b_), 0, 0, 360, (90, 95, 85), 2, cv2.LINE_AA)
        cv2.ellipse(al, c, (a_, b_), 0, 0, 360, 0.95, 2, cv2.LINE_AA)
        cv2.ellipse(sp, c, (a_ - 3, b_ - 3), 0, 0, 360, (130, 135, 120), 1, cv2.LINE_AA)
        bg = _paste(bg, sp, _soft(al, 0.6), *rng.uniform(40, SIZE - 40, 2), rng.uniform(0, 360), s.scale)
    return bg


def babesia(rng, s: Scope):
    bg, cells = _blood_bg(rng)
    idx = rng.choice(len(cells), size=min(len(cells), int(rng.integers(8, 18))), replace=False)
    for i in idx:
        x, y, r = cells[i]
        ang = rng.uniform(0, 2 * np.pi)
        for k in (0, 1) if rng.random() < 0.75 else (0,):  # paires piriformes
            a = np.zeros((SIZE, SIZE), np.float32)
            th = ang + k * (np.pi / 3)
            px, py = x + 4 * math.cos(th), y + 4 * math.sin(th)
            cv2.ellipse(a, (int(px), int(py)), (5, 3), math.degrees(th), 0, 360, 1.0, -1, cv2.LINE_AA)
            cv2.circle(a, (int(px - 3 * math.cos(th)), int(py - 3 * math.sin(th))), 2, 1.0, -1, cv2.LINE_AA)
            bg = _blend(bg, np.ones_like(bg) * np.array((105, 55, 140)), _soft(a, 0.6) * 0.95)
    return bg


def demodex(rng, s: Scope):
    bg = _skin_bg(rng)
    for _ in range(int(rng.integers(1, 3))):
        sp, al = _sprite(300)
        cy = 150
        L = int(rng.uniform(220, 250))
        x0 = 150 - L // 2
        pts_top, pts_bot = [], []
        for i in range(41):
            t = i / 40
            x = x0 + t * L
            if t < 0.06:
                w = 8 + 40 * t / 0.06 * 0.4
            elif t < 0.38:
                w = 22
            else:
                w = 22 * (1 - (t - 0.38) / 0.62) ** 0.7 + 3
            pts_top.append((x, cy - w))
            pts_bot.append((x, cy + w))
        poly = np.array(pts_top + pts_bot[::-1], np.int32)
        cv2.fillPoly(sp, [poly], (178, 176, 162), cv2.LINE_AA)
        cv2.fillPoly(al, [poly], 0.75, cv2.LINE_AA)
        for j in range(4):  # 4 paires de pattes courtes
            lx = int(x0 + L * (0.1 + 0.07 * j))
            for sgn in (-1, 1):
                p1 = (lx, cy + sgn * 22)
                p2 = (lx + 4, cy + sgn * 31)
                cv2.line(sp, p1, p2, (120, 118, 105), 4, cv2.LINE_AA)
                cv2.line(al, p1, p2, 0.9, 4, cv2.LINE_AA)
        for i in range(int(L * 0.4), L - 6, 5):  # stries transversales de l'opisthosome
            t = i / L
            w = 22 * (1 - (t - 0.38) / 0.62) ** 0.7 + 3
            cv2.line(sp, (x0 + i, int(cy - w + 2)), (x0 + i, int(cy + w - 2)), (140, 138, 125), 1, cv2.LINE_AA)
        cv2.polylines(sp, [poly], True, (95, 95, 85), 2, cv2.LINE_AA)
        cv2.polylines(al, [poly], True, 0.95, 2, cv2.LINE_AA)
        bg = _paste(bg, sp, _soft(al, 0.7), *rng.uniform(130, SIZE - 130, 2), rng.uniform(0, 360), s.scale * 0.95)
    return bg


def microsporum(rng, s: Scope):
    bg = _lpcb_bg(rng)
    for _ in range(int(rng.integers(2, 5))):  # hyphes septées
        pts = [rng.uniform(0, SIZE, 2)]
        ang = rng.uniform(0, 2 * np.pi)
        for _ in range(12):
            ang += rng.normal(0, 0.25)
            pts.append(pts[-1] + 18 * np.array([math.cos(ang), math.sin(ang)]))
        a = np.zeros((SIZE, SIZE), np.float32)
        cv2.polylines(a, [np.array(pts, np.int32)], False, 1.0, 5, cv2.LINE_AA)
        bg = _blend(bg, np.ones_like(bg) * np.array((70, 90, 170)), _soft(a, 0.8) * 0.55)
    for _ in range(int(rng.integers(2, 4))):
        sp, al = _sprite(200)
        L, W = int(rng.uniform(110, 130)), rng.uniform(16, 20)
        x0, cy = 100 - L // 2, 100
        top, bot = [], []
        for i in range(31):
            t = i / 30
            w = W * math.sin(math.pi * t) ** 0.85 + 2
            top.append((x0 + t * L, cy - w))
            bot.append((x0 + t * L, cy + w))
        poly = np.array(top + bot[::-1], np.int32)
        cv2.fillPoly(sp, [poly], (150, 168, 222), cv2.LINE_AA)
        cv2.fillPoly(al, [poly], 0.85, cv2.LINE_AA)
        n_sept = int(rng.integers(6, 10))
        for k in range(1, n_sept):  # cloisons
            t = k / n_sept
            w = W * math.sin(math.pi * t) ** 0.85
            x = int(x0 + t * L)
            cv2.line(sp, (x, int(cy - w)), (x, int(cy + w)), (60, 78, 160), 2, cv2.LINE_AA)
        cv2.polylines(sp, [poly], True, (50, 68, 150), 4, cv2.LINE_AA)
        cv2.polylines(al, [poly], True, 1.0, 4, cv2.LINE_AA)
        for p in top[3:-3] + bot[3:-3]:  # paroi échinulée (rugueuse)
            if rng.random() < 0.6:
                q = (int(p[0] + rng.integers(-2, 3)), int(p[1] + (-3 if p in top else 3)))
                cv2.circle(sp, q, 1, (50, 68, 150), -1)
                cv2.circle(al, q, 1, 1.0, -1)
        bg = _paste(bg, sp, _soft(al, 0.7), *rng.uniform(80, SIZE - 80, 2), rng.uniform(0, 360), s.scale)
    return bg


def malassezia(rng, s: Scope):
    bg = _diffquik_bg(rng)
    for _ in range(int(rng.integers(2, 5))):  # amas de levures
        cx, cy = rng.uniform(60, SIZE - 60, 2)
        for _ in range(int(rng.integers(10, 30))):
            x, y = cx + rng.normal(0, 22), cy + rng.normal(0, 22)
            ang = rng.uniform(0, 2 * np.pi)
            a = np.zeros((SIZE, SIZE), np.float32)
            r1, r2 = rng.uniform(4.5, 6), rng.uniform(3, 4.2)
            cv2.circle(a, (int(x), int(y)), int(r1 * s.scale), 1.0, -1, cv2.LINE_AA)
            cv2.circle(a, (int(x + (r1 + r2 - 2) * math.cos(ang) * s.scale),
                           int(y + (r1 + r2 - 2) * math.sin(ang) * s.scale)), int(r2 * s.scale), 1.0, -1, cv2.LINE_AA)
            bg = _blend(bg, np.ones_like(bg) * np.array((88, 48, 138)), _soft(a, 0.6) * 0.92)
    return bg


# ------------------------------------------------- inconnus (hors bibliothèque)
def pollen(rng, s: Scope):
    bg = _feces_bg(rng)
    for _ in range(int(rng.integers(2, 6))):
        sp, al = _sprite(120)
        c = (60, 60)
        R = int(rng.uniform(22, 30))
        cv2.circle(sp, c, R, (222, 192, 96), -1, cv2.LINE_AA)
        cv2.circle(al, c, R, 0.85, -1, cv2.LINE_AA)
        for t in np.linspace(0, 2 * np.pi, 24, endpoint=False):
            p1 = (int(c[0] + R * math.cos(t)), int(c[1] + R * math.sin(t)))
            p2 = (int(c[0] + (R + 7) * math.cos(t)), int(c[1] + (R + 7) * math.sin(t)))
            cv2.line(sp, p1, p2, (180, 150, 60), 2, cv2.LINE_AA)
            cv2.line(al, p1, p2, 0.9, 2, cv2.LINE_AA)
        bg = _paste(bg, sp, _soft(al, 0.6), *rng.uniform(60, SIZE - 60, 2), 0, s.scale)
    return bg


def bubbles(rng, s: Scope):
    bg = _feces_bg(rng)
    for _ in range(int(rng.integers(3, 9))):
        a = np.zeros((SIZE, SIZE), np.float32)
        x, y = rng.uniform(30, SIZE - 30, 2)
        r = rng.uniform(12, 55)
        cv2.circle(a, (int(x), int(y)), int(r), 1.0, int(max(3, r / 6)), cv2.LINE_AA)
        bg = _blend(bg, np.ones_like(bg) * 40, _soft(a, 1.2) * 0.85)
        b = np.zeros((SIZE, SIZE), np.float32)
        cv2.circle(b, (int(x - r / 4), int(y - r / 4)), int(max(2, r / 6)), 1.0, -1, cv2.LINE_AA)
        bg = _blend(bg, np.ones_like(bg) * 252, _soft(b, 1.5) * 0.9)
    return bg


def normal_blood(rng, s: Scope):
    return _blood_bg(rng)[0]


def debris_only(rng, s: Scope):
    return _debris(_feces_bg(rng), rng, n=40)


KNOWN = {
    "strongyle": (strongyle, "feces"),
    "toxocara": (toxocara, "feces"),
    "trichuris": (trichuris, "feces"),
    "eimeria": (eimeria, "feces"),
    "babesia": (babesia, "blood"),
    "demodex": (demodex, "skin"),
    "malassezia": (malassezia, "skin"),
    "microsporum": (microsporum, "mycology"),
    # Références « négatives » / artefacts : elles apprennent au système à
    # reconnaître ce qui N'EST PAS un parasite.
    "bulles_air": (bubbles, "feces"),
    "sang_normal": (normal_blood, "blood"),
}
# Jamais présents dans la bibliothèque : servent à tester l'abstention.
UNKNOWN = {
    "pollen": (pollen, "feces"),
    "debris": (debris_only, "feces"),
}


def apply_scope(img: np.ndarray, s: Scope, rng) -> np.ndarray:
    yy, xx = np.mgrid[0:SIZE, 0:SIZE].astype(np.float32) / SIZE - 0.5
    vign = 1 - s.vignette * (xx**2 + yy**2) * 2.2
    grad = 1 + 0.08 * (xx * math.cos(s.grad_angle) + yy * math.sin(s.grad_angle))
    out = img * s.tint * (vign * grad)[..., None]
    if s.blur > 0.05:
        out = cv2.GaussianBlur(out, (0, 0), s.blur)
    out = out + rng.normal(0, s.noise, out.shape)
    out = np.clip(out, 0, 255) / 255.0
    out = np.power(out, s.gamma) * 255
    return np.clip(out, 0, 255).astype(np.uint8)


def render(name: str, rng: np.random.Generator, scope: Scope) -> np.ndarray:
    fn = (KNOWN.get(name) or UNKNOWN.get(name))[0]
    return apply_scope(fn(rng, scope), scope, rng)
