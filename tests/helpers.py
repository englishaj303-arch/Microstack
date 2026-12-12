"""Sdílené pomocné funkce testů (syntetické scény a stacky)."""
import cv2
import numpy as np


def texture(h, w, seed=0):
    t = np.random.default_rng(seed).random((h, w, 3)).astype(np.float32)
    t = cv2.GaussianBlur(t, (0, 0), 1.2)
    return np.clip((t - t.min()) / (t.max() - t.min()), 0, 1)


def make_stack(scene, n=9, depths=(2, 6)):
    h, w = scene.shape[:2]
    out = []
    for k in range(n):
        left = cv2.GaussianBlur(scene, (0, 0), 0.01 + abs(k - depths[0]) * 1.5)
        right = cv2.GaussianBlur(scene, (0, 0), 0.01 + abs(k - depths[1]) * 1.5)
        f = np.concatenate([left[:, : w // 2], right[:, w // 2:]], axis=1)
        s = 1 + 0.0006 * (k - n // 2)                      # focus breathing
        m = np.array([[s, 0, 0.8 * (k - n // 2)], [0, s, -0.5 * (k - n // 2)]], np.float32)
        f = cv2.warpAffine(f, m, (w, h), borderMode=cv2.BORDER_REFLECT)
        out.append(np.clip(f * (1 + 0.01 * (k - n // 2)), 0, 1).astype(np.float32))
    return out


def mse(a, b, m=30):
    return float(((a[m:-m, m:-m] - b[m:-m, m:-m]) ** 2).mean())
