from __future__ import annotations

import logging
import re
import unicodedata
from datetime import date
import cv2
import numpy as np

from app.data.divipola import KNOWN_CITY_TOKENS, find_department_for_city
from app.models import ExtractedIdentity
from app.parsers.mrz_co_digital import find_td1_mrz_lines, parse_td1_mrz_lines
from app.vision.expedicion_ocr import _run_ocr_texts
from app.vision.image_prep import apply_clahe, to_gray, upscale


logger = logging.getLogger("cedula_azul_ocr")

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

# Acepta formatos como 15/06/2023, 15-06-2023, 15 JUN 2023, 15-JUN-2023
NUMERIC_DATE_RE = re.compile(r"(?<!\d)(\d{1,2})\s*[-/\.]\s*(\d{1,2})\s*[-/\.]\s*(\d{4})(?!\d)")
TEXT_DATE_RE = re.compile(
    r"(?<!\d)(\d{1,2})\s*[-/\.\s,–—]?\s*([A-Z0158]{3})\s*[-/\.\s,–—]?\s*(\d{4})(?!\d)"
)
NUIP_FORMATTED_RE = re.compile(r"(?<!\d)(\d{1,3}(?:[.,]\d{3}){1,3}|\d{6,10})(?!\d)")
NAME_CLEAN_RE = re.compile(r"[^A-ZÑÁÉÍÓÚÜ ]+")


class DigitalIdNotReadableError(ValueError):
    """No se pudieron extraer los datos mínimos de la cédula azul."""


def _norm_upper(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.upper())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _clean_name_line(text: str) -> str:
    upper = text.upper().replace("\x00", " ")
    cleaned = NAME_CLEAN_RE.sub(" ", upper)
    return re.sub(r"\s+", " ", cleaned).strip()


def _fuzzy_month(token: str) -> int | None:
    if token in MONTH_MAP:
        return MONTH_MAP[token]
    fixed = token.replace("0", "O").replace("1", "I").replace("5", "S").replace("8", "B")
    if fixed in MONTH_MAP:
        return MONTH_MAP[fixed]
    matches = [num for name, num in MONTH_MAP.items() if sum(a != b for a, b in zip(fixed, name)) == 1]
    unique = set(matches)
    return next(iter(unique)) if len(unique) == 1 else None


def _parse_date_from_text(line_norm: str, allow_future: bool = False) -> date | None:
    for m in TEXT_DATE_RE.finditer(line_norm):
        month_num = _fuzzy_month(m.group(2))
        if month_num is None:
            continue
        try:
            d = date(int(m.group(3)), month_num, int(m.group(1)))
            if 1900 <= d.year <= 2060 and (allow_future or d <= date.today()):
                return d
        except ValueError:
            continue

    for m in NUMERIC_DATE_RE.finditer(line_norm):
        try:
            day_i = int(m.group(1))
            month_i = int(m.group(2))
            year_i = int(m.group(3))
            d = date(year_i, month_i, day_i)
            if 1900 <= d.year <= 2060 and (allow_future or d <= date.today()):
                return d
        except ValueError:
            continue
    return None


def _is_label_line(norm: str) -> bool:
    labels = (
        "REPUBLICA",
        "COLOMBIA",
        "IDENTIFICACION",
        "CEDULA",
        "CIUDADANIA",
        "NUIP",
        "APELLIDO",
        "NOMBRE",
        "NACIONALIDAD",
        "NACIMIENTO",
        "EXPEDICION",
        "EXPIRACION",
        "ESTATURA",
        "SEXO",
        "LUGAR",
        "FECHA",
        "FIRMA",
        "REGISTRADOR",
    )
    return any(lbl in norm for lbl in labels)


def _split_two_parts(raw: str) -> tuple[str, str]:
    tokens = [t for t in _clean_name_line(raw).split(" ") if t]
    if not tokens:
        return "", ""
    if len(tokens) == 1:
        return tokens[0], ""
    if len(tokens) == 2:
        return tokens[0], tokens[1]
    # Para nombres/apellidos compuestos ("DE LA CRUZ PEREZ"), mantenemos primer token vs resto
    return tokens[0], " ".join(tokens[1:])


def _extract_place_text(raw: str) -> str:
    norm = _norm_upper(raw)
    for stop in (
        "LUGAR DE EXPEDICION",
        "LUGAR DE NACIMIENTO",
        "FECHA DE EXPEDICION",
        "FECHA DE NACIMIENTO",
        "EXPEDICION",
        "NACIMIENTO",
        "LUGAR",
        "FECHA",
        "ESTATURA",
        "SEXO",
    ):
        norm = norm.replace(stop, " ")
    norm = re.sub(r"[^A-Z0-9\.\-\s]", " ", norm)
    norm = re.sub(r"\s+", " ", norm).strip(" .-")
    if len(norm) < 3 or re.fullmatch(r"[\d\s]+", norm):
        return ""
    return norm[:60]


def _place_known(place: str) -> bool:
    norm = _norm_upper(place).replace(" D.C.", "").replace(" DC", "")
    tokens = [t for t in re.split(r"[\s\(\)\-,]+", norm) if len(t) >= 4]
    return any(t in KNOWN_CITY_TOKENS for t in tokens)


def parse_cedula_azul_lines(raw_lines: list[str]) -> ExtractedIdentity:
    """Extrae los campos de la cédula digital (azul) a partir de líneas OCR del frente
    (o usa MRZ TD1 si las líneas corresponden al reverso).
    """
    if not raw_lines:
        raise DigitalIdNotReadableError("No se detectó texto legible en la imagen.")

    # Si el usuario subió por error el reverso con MRZ, usarlo como respaldo
    mrz_lines = find_td1_mrz_lines(raw_lines)
    if mrz_lines is not None:
        return parse_td1_mrz_lines(*mrz_lines)

    warnings: list[str] = []
    norm_lines = [_norm_upper(line) for line in raw_lines]

    # 1) Número de documento (NUIP)
    doc_digits = ""
    for idx, norm in enumerate(norm_lines):
        if "NUIP" in norm or "NUMERO" in norm:
            search_block = norm + " " + (norm_lines[idx + 1] if idx + 1 < len(norm_lines) else "")
            for m in NUIP_FORMATTED_RE.finditer(search_block):
                digits = re.sub(r"\D", "", m.group(1)).lstrip("0")
                if 6 <= len(digits) <= 10:
                    doc_digits = digits
                    break
        if doc_digits:
            break

    if not doc_digits:
        # Respaldo: buscar número con puntos de miles (1.020.304.050) o bloque de 7-10 dígitos
        for norm in norm_lines:
            if any(k in norm for k in ("ESTATURA", "EXPED", "NACIM", "EXPIR")):
                continue
            for m in NUIP_FORMATTED_RE.finditer(norm):
                raw_num = m.group(1)
                digits = re.sub(r"\D", "", raw_num).lstrip("0")
                if ("." in raw_num or "," in raw_num or len(digits) >= 7) and 6 <= len(digits) <= 10:
                    doc_digits = digits
                    break
            if doc_digits:
                break

    if not doc_digits:
        raise DigitalIdNotReadableError(
            "No se pudo leer el número de cédula (NUIP) en la cédula azul. Toma la foto más de frente y sin reflejos."
        )

    # 2) Apellidos y Nombres (siguen las etiquetas APELLIDOS / NOMBRES en el frente)
    apellidos_raw = ""
    nombres_raw = ""
    for idx, norm in enumerate(norm_lines):
        if "APELLIDO" in norm and not apellidos_raw:
            inline = re.sub(r".*APELLIDOS?\s*:?", "", raw_lines[idx], flags=re.IGNORECASE).strip()
            if inline and not _is_label_line(_norm_upper(inline)):
                apellidos_raw = inline
            elif idx + 1 < len(raw_lines) and not _is_label_line(norm_lines[idx + 1]):
                apellidos_raw = raw_lines[idx + 1]
        elif "NOMBRE" in norm and not nombres_raw:
            inline = re.sub(r".*NOMBRES?\s*:?", "", raw_lines[idx], flags=re.IGNORECASE).strip()
            if inline and not _is_label_line(_norm_upper(inline)):
                nombres_raw = inline
            elif idx + 1 < len(raw_lines) and not _is_label_line(norm_lines[idx + 1]):
                nombres_raw = raw_lines[idx + 1]

    primer_apellido, segundo_apellido = _split_two_parts(apellidos_raw)
    primer_nombre, segundo_nombre = _split_two_parts(nombres_raw)
    if not primer_apellido or not primer_nombre:
        warnings.append("Verifica los nombres y apellidos leídos por OCR.")

    # 3) Fechas (Nacimiento, Expedición, Expiración) y Lugares
    fecha_nacimiento_dt: date | None = None
    fecha_expedicion_dt: date | None = None
    fecha_expiracion_dt: date | None = None
    lugar_nacimiento = ""
    lugar_expedicion = ""

    for idx, norm in enumerate(norm_lines):
        window = norm_lines[idx + 1 : idx + 4]
        if "NACIMIENTO" in norm and "LUGAR" not in norm and fecha_nacimiento_dt is None:
            d = _parse_date_from_text(norm)
            if d is None:
                for cand_line in window:
                    d = _parse_date_from_text(cand_line)
                    if d:
                        break
            if d and d <= date.today():
                fecha_nacimiento_dt = d
        elif "EXPEDICION" in norm and "LUGAR" not in norm and fecha_expedicion_dt is None:
            d = _parse_date_from_text(norm)
            if d is None:
                for cand_line in window:
                    d = _parse_date_from_text(cand_line)
                    if d:
                        break
            if d and d <= date.today():
                fecha_expedicion_dt = d
        elif "EXPIRACION" in norm and fecha_expiracion_dt is None:
            d = _parse_date_from_text(norm, allow_future=True)
            if d is None:
                for cand_line in window:
                    d = _parse_date_from_text(cand_line, allow_future=True)
                    if d:
                        break
            if d:
                fecha_expiracion_dt = d
        elif "LUGAR DE NACIMIENTO" in norm and not lugar_nacimiento:
            cand = _extract_place_text(norm)
            if not cand:
                for cand_line in window:
                    if _parse_date_from_text(cand_line, allow_future=True) is not None or _is_label_line(cand_line):
                        continue
                    cand = _extract_place_text(cand_line)
                    if cand:
                        break
            lugar_nacimiento = cand
        elif "LUGAR DE EXPEDICION" in norm and not lugar_expedicion:
            cand = _extract_place_text(norm)
            if not cand:
                for cand_line in window:
                    if _parse_date_from_text(cand_line, allow_future=True) is not None or _is_label_line(cand_line):
                        continue
                    cand = _extract_place_text(cand_line)
                    if cand:
                        break
            lugar_expedicion = cand

    # Fallback cronológico si las etiquetas de fecha salieron cortadas por brillo
    all_dates: list[date] = []
    for norm in norm_lines:
        d = _parse_date_from_text(norm, allow_future=True)
        if d and d not in all_dates:
            all_dates.append(d)

    past_dates = sorted(d for d in all_dates if d <= date.today())
    if fecha_nacimiento_dt is None and past_dates:
        fecha_nacimiento_dt = past_dates[0]
        warnings.append("Fecha de nacimiento inferida por orden cronológico; verifícala.")

    if fecha_expedicion_dt is None:
        if fecha_expiracion_dt is not None:
            # La cédula digital vence 10 años después de expedirse
            try:
                inferred = date(
                    fecha_expiracion_dt.year - 10,
                    fecha_expiracion_dt.month,
                    fecha_expiracion_dt.day,
                )
                if inferred <= date.today() and (
                    fecha_nacimiento_dt is None or (inferred - fecha_nacimiento_dt).days / 365.25 >= 17.0
                ):
                    fecha_expedicion_dt = inferred
            except ValueError:
                pass
        if fecha_expedicion_dt is None and past_dates:
            for d in past_dates:
                if fecha_nacimiento_dt is None or (d - fecha_nacimiento_dt).days / 365.25 >= 17.0:
                    fecha_expedicion_dt = d
                    break

    fecha_nacimiento = fecha_nacimiento_dt.isoformat() if fecha_nacimiento_dt else ""
    fecha_expedicion = fecha_expedicion_dt.isoformat() if fecha_expedicion_dt else ""
    departamento_nacimiento = find_department_for_city(lugar_nacimiento)

    exp_conf = "none"
    exp_warn = ""
    if fecha_expedicion:
        if lugar_expedicion and _place_known(lugar_expedicion):
            exp_conf = "high"
        else:
            exp_conf = "medium"
            exp_warn = "Verifica la fecha y lugar de expedición leídos por OCR."
    else:
        exp_conf = "low"
        exp_warn = "No se detectó la fecha de expedición con claridad. Ingrésala manualmente."

    nombres_completos = " ".join(x for x in (primer_nombre, segundo_nombre) if x)
    apellidos_completos = " ".join(x for x in (primer_apellido, segundo_apellido) if x)
    nombre_completo = " ".join(x for x in (nombres_completos, apellidos_completos) if x)

    return ExtractedIdentity(
        tipoDocumento="CC",
        numeroDocumento=doc_digits,
        primerApellido=primer_apellido,
        segundoApellido=segundo_apellido,
        primerNombre=primer_nombre,
        segundoNombre=segundo_nombre,
        nombresCompletos=nombres_completos,
        apellidosCompletos=apellidos_completos,
        nombreCompleto=nombre_completo,
        fechaNacimiento=fecha_nacimiento,
        departamentoNacimiento=departamento_nacimiento,
        municipioNacimiento=lugar_nacimiento,
        fechaExpedicion=fecha_expedicion,
        lugarExpedicion=lugar_expedicion,
        expedicionConfidence=exp_conf,  # type: ignore[arg-type]
        expedicionWarning=exp_warn,
        rawWarnings=warnings,
    )


def extract_cedula_azul(
    image_bgr: np.ndarray,
    ocr_texts_override: list[str] | None = None,
) -> ExtractedIdentity:
    """Ejecuta RapidOCR multi-pasada (normal, CLAHE y rotaciones) sobre el frente de la cédula azul."""
    if ocr_texts_override is not None:
        return parse_cedula_azul_lines(ocr_texts_override)

    clahe_bgr = cv2.cvtColor(apply_clahe(to_gray(image_bgr)), cv2.COLOR_GRAY2BGR)
    h, w = image_bgr.shape[:2]
    base_up = upscale(clahe_bgr, 1.4) if w < 1400 else clahe_bgr

    candidates: list[tuple[str, np.ndarray]] = [
        ("color_direct", image_bgr),
        ("clahe", base_up),
        ("rot_90", cv2.rotate(image_bgr, cv2.ROTATE_90_CLOCKWISE)),
        ("rot_270", cv2.rotate(image_bgr, cv2.ROTATE_90_COUNTERCLOCKWISE)),
        ("rot_180", cv2.rotate(image_bgr, cv2.ROTATE_180)),
    ]

    last_err: Exception | None = None
    best: ExtractedIdentity | None = None
    for pass_name, img in candidates:
        lines = _run_ocr_texts(img)
        if not lines:
            continue
        try:
            parsed = parse_cedula_azul_lines(lines)
            logger.info(
                "azul_ocr_pass=%s lines=%d has_name=%s has_exp=%s",
                pass_name,
                len(lines),
                bool(parsed.nombre_completo),
                bool(parsed.fecha_expedicion),
            )
            if parsed.nombre_completo and parsed.fecha_expedicion:
                return parsed
            if best is None or (parsed.nombre_completo and not best.nombre_completo):
                best = parsed
        except DigitalIdNotReadableError as exc:
            last_err = exc
            continue

    if best is not None:
        return best
    if last_err is not None:
        raise last_err
    raise DigitalIdNotReadableError(
        "No se pudo leer la cédula azul. Evita reflejos del policarbonato y toma la foto de frente con buena luz."
    )
