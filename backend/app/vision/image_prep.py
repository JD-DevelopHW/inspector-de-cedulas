from __future__ import annotations

import io
import math
import cv2
import numpy as np
from PIL import Image, ImageOps


class InvalidImageError(ValueError):
    """El archivo subido no es una imagen válida o está corrupto."""


def load_image_bgr(raw_bytes: bytes, max_dimension: int = 2400) -> np.ndarray:
    """Carga bytes de imagen en memoria, corrige orientación EXIF y limita tamaño máximo."""
    if not raw_bytes or len(raw_bytes) < 32:
        raise InvalidImageError("El archivo de imagen está vacío o es demasiado pequeño.")

    try:
        with Image.open(io.BytesIO(raw_bytes)) as pil_img:
            if pil_img.format not in ("JPEG", "PNG", "WEBP", "BMP", "TIFF", "MPO"):
                raise InvalidImageError(f"Formato de imagen no soportado: {pil_img.format}")
            transposed = ImageOps.exif_transpose(pil_img)
            rgb = transposed.convert("RGB")
            w, h = rgb.size
            if w < 100 or h < 60:
                raise InvalidImageError("La imagen es demasiado pequeña para leer el código PDF417.")
            max_side = max(w, h)
            if max_side > max_dimension:
                scale = max_dimension / max_side
                rgb = rgb.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
            arr = np.array(rgb)
    except InvalidImageError:
        raise
    except Exception as exc:
        raise InvalidImageError("No se pudo abrir la imagen subida.") from exc

    return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)


def to_gray(image_bgr: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)


def apply_clahe(gray: np.ndarray) -> np.ndarray:
    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
    return clahe.apply(gray)


def sharpen(gray: np.ndarray) -> np.ndarray:
    blurred = cv2.GaussianBlur(gray, (0, 0), sigmaX=1.2)
    return cv2.addWeighted(gray, 1.6, blurred, -0.6, 0)


def adaptive_binarize(gray: np.ndarray) -> np.ndarray:
    return cv2.adaptiveThreshold(
        gray,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        11,
    )


def otsu_binarize(gray: np.ndarray) -> np.ndarray:
    blurred = cv2.GaussianBlur(gray, (3, 3), 0)
    _, binary = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return binary


def upscale(image: np.ndarray, factor: float = 1.5) -> np.ndarray:
    return cv2.resize(image, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)


def rotate_image_bound(image: np.ndarray, angle_deg: float) -> np.ndarray:
    """Rota la imagen sin recortar esquinas (útil para des-inclinar el reverso antes del OCR)."""
    if abs(angle_deg) < 0.8:
        return image
    h, w = image.shape[:2]
    center = (w / 2.0, h / 2.0)
    matrix = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
    cos = abs(matrix[0, 0])
    sin = abs(matrix[0, 1])
    new_w = int((h * sin) + (w * cos))
    new_h = int((h * cos) + (w * sin))
    matrix[0, 2] += (new_w / 2.0) - center[0]
    matrix[1, 2] += (new_h / 2.0) - center[1]
    return cv2.warpAffine(
        image,
        matrix,
        (new_w, new_h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )


def barcode_angle_degrees(points: list[tuple[int, int]]) -> float:
    """Calcula el ángulo del lado más largo del polígono PDF417 (en grados)."""
    if len(points) < 4:
        return 0.0
    # El PDF417 es mucho más ancho que alto; el lado superior va de p0 -> p1 normalmente
    dx = points[1][0] - points[0][0]
    dy = points[1][1] - points[0][1]
    return math.degrees(math.atan2(dy, dx))
