from __future__ import annotations

from dataclasses import dataclass
import cv2
import numpy as np
import zxingcpp

from app.vision.image_prep import (
    adaptive_binarize,
    apply_clahe,
    otsu_binarize,
    sharpen,
    to_gray,
    upscale,
)


class Pdf417NotFoundError(ValueError):
    """No se detectó un código PDF417 legible en la imagen."""


@dataclass
class Pdf417DecodeResult:
    raw_bytes: bytes
    position: list[tuple[int, int]]
    rotation_applied_deg: int
    pass_name: str


def _read_pdf417(image: np.ndarray) -> zxingcpp.Barcode | None:
    results = zxingcpp.read_barcodes(
        image,
        formats=zxingcpp.BarcodeFormat.PDF417,
        try_rotate=True,
        try_invert=True,
        try_downscale=True,
    )
    if not results:
        return None
    # Preferir el primer resultado con payload binario no vacío
    for res in results:
        if getattr(res, "bytes", None):
            return res
    return results[0]


def _extract_points(barcode: zxingcpp.Barcode) -> list[tuple[int, int]]:
    pos = barcode.position
    return [
        (int(pos.top_left.x), int(pos.top_left.y)),
        (int(pos.top_right.x), int(pos.top_right.y)),
        (int(pos.bottom_right.x), int(pos.bottom_right.y)),
        (int(pos.bottom_left.x), int(pos.bottom_left.y)),
    ]


def decode_pdf417(image_bgr: np.ndarray) -> Pdf417DecodeResult:
    """Ejecuta un pipeline multi-pasada tolerante a fotos de celular con brillo o inclinación."""
    gray = to_gray(image_bgr)
    clahe = apply_clahe(gray)
    sharp = sharpen(clahe)

    candidates: list[tuple[str, np.ndarray, int]] = [
        ("gray_direct", gray, 0),
        ("clahe", clahe, 0),
        ("clahe_sharp", sharp, 0),
        ("otsu", otsu_binarize(clahe), 0),
        ("adaptive", adaptive_binarize(clahe), 0),
    ]

    h, w = gray.shape[:2]
    if w < 1400:
        up = upscale(sharp, 1.5)
        candidates.append(("upscale_sharp", up, 0))
        candidates.append(("upscale_otsu", otsu_binarize(up), 0))

    # Bandas horizontales típicas del reverso (mitad inferior y mitad superior)
    candidates.append(("crop_bottom", sharp[int(h * 0.35) :, :], 0))
    candidates.append(("crop_top", sharp[: int(h * 0.65), :], 0))

    # Rotaciones explícitas para fotos verticales/invertidas
    for angle, cv_code in (
        (90, cv2.ROTATE_90_CLOCKWISE),
        (180, cv2.ROTATE_180),
        (270, cv2.ROTATE_90_COUNTERCLOCKWISE),
    ):
        rotated = cv2.rotate(clahe, cv_code)
        candidates.append((f"rot_{angle}", rotated, angle))

    for pass_name, candidate_img, rot in candidates:
        barcode = _read_pdf417(candidate_img)
        if barcode is not None:
            raw = bytes(barcode.bytes) if getattr(barcode, "bytes", None) else barcode.text.encode("latin-1", errors="ignore")
            if raw:
                return Pdf417DecodeResult(
                    raw_bytes=raw,
                    position=_extract_points(barcode),
                    rotation_applied_deg=rot,
                    pass_name=pass_name,
                )

    raise Pdf417NotFoundError(
        "No se pudo leer el código PDF417. Acerca la cédula, evita reflejos del holograma y toma la foto de frente con buena luz."
    )
