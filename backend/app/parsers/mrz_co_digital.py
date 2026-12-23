from __future__ import annotations

import re
from datetime import date

from app.models import DocumentSource, ExtractedIdentity


MRZ_LINE_RE = re.compile(r"^[A-Z0-9<]{28,32}$")
DATE6_RE = re.compile(r"^\d{6}$")


def _mrz_char_value(ch: str) -> int:
    if ch == "<":
        return 0
    if "0" <= ch <= "9":
        return ord(ch) - ord("0")
    if "A" <= ch <= "Z":
        return ord(ch) - ord("A") + 10
    return 0


def _mrz_check_digit(field: str) -> str:
    weights = (7, 3, 1)
    total = sum(_mrz_char_value(c) * weights[i % 3] for i, c in enumerate(field))
    return str(total % 10)


def _normalize_mrz_line(raw: str) -> str:
    cleaned = raw.upper().strip().replace(" ", "")
    # Normalizar caracteres que OCR suele confundir con '<'
    cleaned = cleaned.replace("«", "<").replace("‹", "<")
    return cleaned


def _parse_yymmdd_birth(yymmdd: str) -> str:
    if not DATE6_RE.match(yymmdd):
        return ""
    yy = int(yymmdd[0:2])
    mm = int(yymmdd[2:4])
    dd = int(yymmdd[4:6])
    today = date.today()
    cur_yy = today.year % 100
    year = (2000 + yy) if yy <= cur_yy else (1900 + yy)
    try:
        parsed = date(year, mm, dd)
        if parsed > today:
            parsed = date(year - 100, mm, dd)
        return parsed.isoformat()
    except ValueError:
        return ""


def _fix_ocr_digits(text: str) -> str:
    return (
        text.replace("O", "0")
        .replace("Q", "0")
        .replace("D", "0")
        .replace("I", "1")
        .replace("L", "1")
        .replace("Z", "2")
        .replace("S", "5")
        .replace("B", "8")
    )


def find_td1_mrz_lines(ocr_lines: list[str]) -> tuple[str, str, str] | None:
    """Busca un bloque de 3 líneas MRZ TD1 (30 caracteres) en líneas OCR."""
    candidates: list[str] = []
    for line in ocr_lines:
        norm = _normalize_mrz_line(line)
        if 26 <= len(norm) <= 34 and ("<" in norm or norm.startswith(("I", "1", "C"))):
            # Ajustar a 30 caracteres rellenando o recortando exceso menor de OCR
            if len(norm) < 30:
                norm = norm.ljust(30, "<")
            elif len(norm) > 30:
                norm = norm[:30]
            if MRZ_LINE_RE.match(norm):
                candidates.append(norm)

    for i in range(len(candidates) - 2):
        l1, l2, l3 = candidates[i], candidates[i + 1], candidates[i + 2]
        if l1[0] in ("I", "1") and "<<" in l3:
            return l1, l2, l3
    return None


def parse_td1_mrz_lines(l1: str, l2: str, l3: str) -> ExtractedIdentity:
    """Parsea 3 líneas MRZ TD1 de la cédula digital colombiana."""
    warnings: list[str] = []
    l1 = _normalize_mrz_line(l1).ljust(30, "<")[:30]
    l2 = _normalize_mrz_line(l2).ljust(30, "<")[:30]
    l3 = _normalize_mrz_line(l3).ljust(30, "<")[:30]

    # Línea 1: [0:2] tipo, [2:5] país, [5:14] doc o opcional, [14] check, [15:30] opcional (en COL suele ir NUIP)
    doc_primary = _fix_ocr_digits(l1[5:14].replace("<", ""))
    doc_optional = _fix_ocr_digits(l1[15:30].replace("<", ""))

    # En cédula digital colombiana, el NUIP de hasta 10 dígitos puede ir en [5:14] o en [15:30]
    doc_digits = ""
    for candidate in (doc_optional, doc_primary):
        digits = re.sub(r"\D", "", candidate).lstrip("0")
        if 6 <= len(digits) <= 10:
            doc_digits = digits
            break
    if not doc_digits:
        digits = re.sub(r"\D", "", doc_primary + doc_optional).lstrip("0")
        if digits:
            doc_digits = digits[:10]

    if not doc_digits:
        raise ValueError("No se pudo extraer el número de documento de la zona MRZ.")

    # Verificar dígito de control si la línea 1 es estándar ICAO
    if l1[14].isdigit() and doc_primary:
        expected = _mrz_check_digit(l1[5:14])
        if expected != l1[14]:
            warnings.append("Dígito de control MRZ no coincide; verifica el número de cédula.")

    # Línea 2: [0:6] fecha nac AAMMDD, [6] check, [7] sexo, [8:14] expiración, [14] check, [15:18] nac
    birth_raw = _fix_ocr_digits(l2[0:6])
    fecha_nacimiento = _parse_yymmdd_birth(birth_raw)
    if not fecha_nacimiento:
        warnings.append("No se pudo validar la fecha de nacimiento en la MRZ.")

    sexo = l2[7] if l2[7] in ("M", "F") else ""

    # Línea 3: APELLIDO1<APELLIDO2<<NOMBRE1<NOMBRE2
    parts = l3.split("<<", 1)
    surnames = [p for p in parts[0].split("<") if p]
    givens = [p for p in (parts[1].split("<") if len(parts) > 1 else []) if p]

    primer_apellido = surnames[0] if len(surnames) >= 1 else ""
    segundo_apellido = " ".join(surnames[1:]) if len(surnames) >= 2 else ""
    primer_nombre = givens[0] if len(givens) >= 1 else ""
    segundo_nombre = " ".join(givens[1:]) if len(givens) >= 2 else ""

    nombres_completos = " ".join(x for x in (primer_nombre, segundo_nombre) if x)
    apellidos_completos = " ".join(x for x in (primer_apellido, segundo_apellido) if x)
    nombre_completo = " ".join(x for x in (nombres_completos, apellidos_completos) if x)

    warnings.append(
        "Leído desde el reverso (MRZ) de la cédula azul: ingresa o toma foto del frente para fecha y lugar de expedición."
    )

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
        sexo=sexo,
        fechaNacimiento=fecha_nacimiento,
        expedicionConfidence="none",
        expedicionWarning="La zona MRZ del reverso no incluye fecha ni lugar de expedición.",
        rawWarnings=warnings,
    )


class MrzColombiaDigitalParserStub:
    """Parser para la zona MRZ TD1 (3 líneas × 30 caracteres) del reverso de la cédula digital."""

    id: DocumentSource = "mrz_co_digital"

    def can_parse(self, raw_bytes: bytes) -> bool:
        try:
            text = raw_bytes.decode("latin-1", errors="ignore")
        except Exception:
            return False
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        return find_td1_mrz_lines(lines) is not None

    def parse(self, raw_bytes: bytes) -> ExtractedIdentity:
        text = raw_bytes.decode("latin-1", errors="ignore")
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        found = find_td1_mrz_lines(lines)
        if not found:
            raise ValueError("No se encontró una zona MRZ TD1 válida.")
        return parse_td1_mrz_lines(*found)
