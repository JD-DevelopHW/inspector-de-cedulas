from __future__ import annotations

import logging
import os
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
import cv2
import numpy as np

from app.data.divipola import KNOWN_CITY_TOKENS
from app.models import OcrConfidence
from app.vision.image_prep import apply_clahe, barcode_angle_degrees, rotate_image_bound, to_gray, upscale


logger = logging.getLogger("cedula_ocr")

MONTH_MAP: dict[str, int] = {
    "ENE": 1,
    "FEB": 2,
    "MAR": 3,
    "ABR": 4,
    "MAY": 5,
    "JUN": 6,
    "JUL": 7,
    "AGO": 8,
    "SEP": 9,
    "SET": 9,
    "OCT": 10,
    "NOV": 11,
    "DIC": 12,
}

# Tolera separadores opcionales y dígitos confundidos por OCR en el mes (0CT, D1C, 5EP, 8BR)
TEXT_DATE_RE = re.compile(
    r"(?<!\d)(\d{1,2})\s*[-/\.\s,–—]?\s*([A-Z0158]{3})\s*[-/\.\s,–—]?\s*(\d{4})(?!\d)"
)
# Respaldo numérico: DD/MM/YYYY o DD-MM-YYYY cerca de etiqueta EXPED
NUMERIC_DATE_RE = re.compile(
    r"(?<!\d)(\d{1,2})\s*[-/\.]\s*(\d{1,2})\s*[-/\.]\s*(\d{4})(?!\d)"
)
# Respaldo ISO: YYYY-MM-DD cerca de etiqueta EXPED
ISO_DATE_RE = re.compile(
    r"(?<!\d)(\d{4})\s*[-/\.]\s*(\d{1,2})\s*[-/\.]\s*(\d{1,2})(?!\d)"
)
NOISE_PLACE_RE = re.compile(r"[^A-Z0-9\.\-\s]")


@dataclass
class ExpedicionOcrResult:
    fecha_expedicion: str = ""
    lugar_expedicion: str = ""
    confidence: OcrConfidence = "none"
    warning: str = ""


_ocr_engine = None


def _get_ocr_engine():
    global _ocr_engine
    if _ocr_engine is None:
        try:
            import importlib.util
            from rapidocr import EngineType, RapidOCR

            if importlib.util.find_spec("openvino") is not None:
                os.environ.setdefault("OPENVINO_TELEMETRY_OPT_IN", "0")
                _ocr_engine = RapidOCR(
                    params={
                        "Det.engine_type": EngineType.OPENVINO,
                        "Cls.engine_type": EngineType.OPENVINO,
                        "Rec.engine_type": EngineType.OPENVINO,
                    }
                )
            else:
                _ocr_engine = RapidOCR()
        except ImportError:
            from rapidocr_onnxruntime import RapidOCR

            _ocr_engine = RapidOCR()
    return _ocr_engine


def _normalize_upper(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.upper())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _fuzzy_month(token: str) -> int | None:
    if token in MONTH_MAP:
        return MONTH_MAP[token]
    fixed = token.replace("0", "O").replace("1", "I").replace("5", "S").replace("8", "B")
    if fixed in MONTH_MAP:
        return MONTH_MAP[fixed]
    matches = [num for name, num in MONTH_MAP.items() if sum(a != b for a, b in zip(fixed, name)) == 1]
    unique = set(matches)
    return next(iter(unique)) if len(unique) == 1 else None


def _build_valid_date(day_s: str, month_num: int, year_s: str) -> date | None:
    try:
        d = date(int(year_s), month_num, int(day_s))
        if d.year < 1940 or d > date.today():
            return None
        return d
    except ValueError:
        return None


def _clean_place(raw_place: str) -> str:
    cleaned = _normalize_upper(raw_place)
    for stop in (
        "FECHA",
        "LUGAR",
        "EXPEDICION",
        "EXPEDIC",
        "INDICE",
        "DERECHO",
        "HUELLA",
        "FIRMA",
        "ESTATURA",
        "SEXO",
        "RH",
        "G.S",
    ):
        cleaned = cleaned.replace(stop, " ")
    cleaned = NOISE_PLACE_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .-")
    if len(cleaned) < 3 or re.fullmatch(r"[\d\s]+", cleaned):
        return ""
    return cleaned[:60]


def _place_matches_colombia(place: str) -> bool:
    if not place:
        return False
    norm = _normalize_upper(place).replace(" D.C.", "").replace(" DC", "")
    tokens = [t for t in re.split(r"[\s\(\)\-,]+", norm) if len(t) >= 4]
    return any(t in KNOWN_CITY_TOKENS for t in tokens)


def parse_expedicion_from_lines(
    ocr_lines: list[str],
    fecha_nacimiento_iso: str = "",
) -> ExpedicionOcrResult:
    """Extrae fecha y lugar de expedición desde líneas OCR ya leídas,
    desambiguando contra la fecha de nacimiento.
    """
    if not ocr_lines:
        return ExpedicionOcrResult(
            confidence="none",
            warning="OCR no detectó texto legible para fecha de expedición.",
        )

    birth_date: date | None = None
    if fecha_nacimiento_iso:
        try:
            birth_date = date.fromisoformat(fecha_nacimiento_iso)
        except ValueError:
            birth_date = None

    candidates: list[tuple[int, date, str, str]] = []
    normalized_lines = [_normalize_upper(line) for line in ocr_lines]

    for idx, norm in enumerate(normalized_lines):
        is_birth_line = "NACIM" in norm and "EXPED" not in norm
        near_exped_label = (
            "EXPED" in norm
            or (idx > 0 and "EXPED" in normalized_lines[idx - 1])
            or (idx + 1 < len(normalized_lines) and "EXPED" in normalized_lines[idx + 1])
        )

        # 1) Fecha con mes textual DD-MMM-AAAA (o pegado / con confusión OCR)
        for m in TEXT_DATE_RE.finditer(norm):
            month_num = _fuzzy_month(m.group(2))
            if month_num is None:
                continue
            cand_date = _build_valid_date(m.group(1), month_num, m.group(3))
            if cand_date is None:
                continue

            if birth_date is not None:
                if cand_date == birth_date:
                    continue
                age_years = (cand_date - birth_date).days / 365.25
                if age_years < 17.0:
                    continue

            after_text = norm[m.end() :]
            place = _clean_place(after_text)
            if not place and idx + 1 < len(normalized_lines):
                next_line = normalized_lines[idx + 1]
                if not TEXT_DATE_RE.search(next_line) and "NACIM" not in next_line and "SEXO" not in next_line:
                    place = _clean_place(next_line)

            score = 50
            if near_exped_label:
                score += 40
            if is_birth_line:
                score -= 60
            if _place_matches_colombia(place):
                score += 20
            if birth_date is not None:
                age_years = (cand_date - birth_date).days / 365.25
                if 17.5 <= age_years <= 85:
                    score += 10

            candidates.append((score, cand_date, place, norm))

        # 2) Respaldo numérico DD/MM/AAAA o YYYY-MM-DD cuando está cerca de EXPED
        if near_exped_label:
            for m in NUMERIC_DATE_RE.finditer(norm):
                try:
                    month_num = int(m.group(2))
                except ValueError:
                    continue
                if not (1 <= month_num <= 12):
                    continue
                cand_date = _build_valid_date(m.group(1), month_num, m.group(3))
                if cand_date is None:
                    continue
                if birth_date is not None and (
                    cand_date == birth_date or (cand_date - birth_date).days / 365.25 < 17.0
                ):
                    continue
                place = _clean_place(norm[m.end() :])
                score = 40 + (15 if _place_matches_colombia(place) else 0)
                candidates.append((score, cand_date, place, norm))

            for m in ISO_DATE_RE.finditer(norm):
                try:
                    month_num = int(m.group(2))
                except ValueError:
                    continue
                if not (1 <= month_num <= 12):
                    continue
                cand_date = _build_valid_date(m.group(3), month_num, m.group(1))
                if cand_date is None:
                    continue
                if birth_date is not None and (
                    cand_date == birth_date or (cand_date - birth_date).days / 365.25 < 17.0
                ):
                    continue
                place = _clean_place(norm[m.end() :])
                score = 40 + (15 if _place_matches_colombia(place) else 0)
                candidates.append((score, cand_date, place, norm))

    if not candidates:
        return ExpedicionOcrResult(
            confidence="low",
            warning="No se detectó la fecha de expedición con claridad. Ingrésala manualmente.",
        )

    candidates.sort(key=lambda item: item[0], reverse=True)
    best_score, best_date, best_place, _ = candidates[0]

    if best_score >= 95:
        confidence: OcrConfidence = "high"
        warning = ""
    elif best_score >= 60:
        confidence = "medium"
        warning = "Verifica la fecha y lugar de expedición detectados por OCR."
    else:
        confidence = "low"
        warning = "Baja confianza en OCR de expedición; revísala antes de autocompletar."

    return ExpedicionOcrResult(
        fecha_expedicion=best_date.isoformat(),
        lugar_expedicion=best_place,
        confidence=confidence,
        warning=warning,
    )


def _run_ocr_texts(image: np.ndarray) -> list[str]:
    engine = _get_ocr_engine()
    output = engine(image)
    if output is None:
        return []

    if hasattr(output, "txts"):
        txts = getattr(output, "txts", None) or []
        boxes = getattr(output, "boxes", None)
        if boxes is not None and len(boxes) == len(txts):
            pairs = sorted(
                zip(boxes, txts),
                key=lambda item: (
                    min(float(p[1]) for p in item[0]),
                    min(float(p[0]) for p in item[0]),
                ),
            )
            return [str(txt).strip() for _, txt in pairs if str(txt).strip()]
        return [str(txt).strip() for txt in txts if str(txt).strip()]

    result = output[0] if isinstance(output, tuple) else output
    if not result:
        return []
    sorted_items = sorted(
        result,
        key=lambda item: (min(p[1] for p in item[0]), min(p[0] for p in item[0])),
    )
    return [str(item[1]).strip() for item in sorted_items if len(item) >= 2 and str(item[1]).strip()]


def _deskew_from_barcode(image: np.ndarray, barcode_position: list[tuple[int, int]] | None) -> np.ndarray:
    """Alinea la imagen en horizontal usando el ángulo del PDF417 (soporta 0°/90°/180°/270° e inclinación)."""
    if not barcode_position or len(barcode_position) != 4:
        return image
    angle = barcode_angle_degrees(barcode_position)
    # Normalizar a rotación cardinal más cercana + inclinación residual
    if 65.0 <= angle <= 115.0:
        base = cv2.rotate(image, cv2.ROTATE_90_COUNTERCLOCKWISE)
        residual = angle - 90.0
    elif -115.0 <= angle <= -65.0:
        base = cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
        residual = angle + 90.0
    elif angle > 155.0 or angle < -155.0:
        base = cv2.rotate(image, cv2.ROTATE_180)
        residual = angle - 180.0 if angle > 0 else angle + 180.0
    else:
        base = image
        residual = angle

    if 0.8 <= abs(residual) <= 25.0:
        return rotate_image_bound(base, residual)
    return base


def extract_expedicion(
    image_bgr: np.ndarray,
    fecha_nacimiento_iso: str = "",
    barcode_position: list[tuple[int, int]] | None = None,
    rotation_applied_deg: int = 0,
    ocr_texts_override: list[str] | None = None,
) -> ExpedicionOcrResult:
    """Extrae fecha y lugar de expedición del reverso de la cédula amarilla usando RapidOCR."""
    if ocr_texts_override is not None:
        return parse_expedicion_from_lines(ocr_texts_override, fecha_nacimiento_iso)

    work_img = image_bgr
    if rotation_applied_deg == 90:
        work_img = cv2.rotate(work_img, cv2.ROTATE_90_CLOCKWISE)
    elif rotation_applied_deg == 180:
        work_img = cv2.rotate(work_img, cv2.ROTATE_180)
    elif rotation_applied_deg == 270:
        work_img = cv2.rotate(work_img, cv2.ROTATE_90_COUNTERCLOCKWISE)

    aligned = _deskew_from_barcode(work_img, barcode_position)
    h, w = aligned.shape[:2]

    # Construir pasadas ordenadas de menor a mayor costo (cubriendo fotos invertidas o letra pequeña)
    clahe_bgr = cv2.cvtColor(apply_clahe(to_gray(aligned)), cv2.COLOR_GRAY2BGR)
    top_half = aligned[: int(h * 0.62), :]
    top_half_enh = cv2.cvtColor(apply_clahe(to_gray(top_half)), cv2.COLOR_GRAY2BGR)
    if top_half_enh.shape[1] < 1400:
        top_half_enh = upscale(top_half_enh, 1.5)

    passes: list[tuple[str, np.ndarray]] = [
        ("aligned_color", aligned),
        ("aligned_clahe", clahe_bgr),
        ("top_half_upscaled", top_half_enh),
        ("rotated_180", cv2.rotate(aligned, cv2.ROTATE_180)),
        ("rotated_90", cv2.rotate(work_img, cv2.ROTATE_90_CLOCKWISE)),
        ("rotated_270", cv2.rotate(work_img, cv2.ROTATE_90_COUNTERCLOCKWISE)),
    ]

    best_result = ExpedicionOcrResult(
        confidence="low",
        warning="No se detectó la fecha de expedición con claridad. Ingrésala manualmente.",
    )
    rank = {"none": 0, "low": 1, "medium": 2, "high": 3}

    try:
        for pass_name, candidate in passes:
            lines = _run_ocr_texts(candidate)
            res = parse_expedicion_from_lines(lines, fecha_nacimiento_iso)
            # Log diagnóstico SIN datos personales (solo métricas)
            logger.info(
                "ocr_pass=%s lines=%d found=%s conf=%s",
                pass_name,
                len(lines),
                bool(res.fecha_expedicion),
                res.confidence,
            )
            if res.fecha_expedicion and rank[res.confidence] > rank[best_result.confidence]:
                best_result = res
            elif res.fecha_expedicion and not best_result.fecha_expedicion:
                best_result = res
            if best_result.fecha_expedicion and best_result.confidence in ("high", "medium"):
                return best_result
        return best_result
    except Exception as exc:
        logger.warning("ocr_error=%s", type(exc).__name__)
        return ExpedicionOcrResult(
            confidence="none",
            warning=f"OCR de expedición no disponible ({type(exc).__name__}); ingrésala manualmente.",
        )
