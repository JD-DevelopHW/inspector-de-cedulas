from __future__ import annotations

import re
from datetime import date

from app.data.divipola import resolve_divipola
from app.models import DocumentSource, ExtractedIdentity


HEADER_MARKER = b"PubDSK_"
# Patrón de respaldo para el bloque demográfico final: sexo + YYYYMMDD + dpto(2) + muni(3) + RH
DEMOGRAPHIC_RE = re.compile(
    r"([MF])(\d{4})(\d{2})(\d{2})(\d{2})(\d{3})[\x00 ]?([ABO]{1,2}[+-])"
)
# Alternativa por si el orden dpto/muni viene separado o con bytes nulos en RH
DATE_AND_DIVIPOLA_RE = re.compile(r"([MF])(\d{4})(\d{2})(\d{2})(\d{2})(\d{3})")
DATE_ONLY_RE = re.compile(r"([MF])(\d{4})(\d{2})(\d{2})")
NAME_CLEAN_RE = re.compile(r"[^A-ZÑÁÉÍÓÚÜ ]+")


def _clean_text(value: str) -> str:
    value = value.replace("\x00", " ").upper()
    value = NAME_CLEAN_RE.sub(" ", value)
    return re.sub(r"\s+", " ", value).strip()


def _valid_date_iso(year_s: str, month_s: str, day_s: str) -> str:
    try:
        y, m, d = int(year_s), int(month_s), int(day_s)
        parsed = date(y, m, d)
        if parsed.year < 1900 or parsed > date.today():
            return ""
        return parsed.isoformat()
    except ValueError:
        return ""


class Pdf417ColombiaLegacyParser:
    """Parser para el código PDF417 (PubDSK_1) de la cédula amarilla colombiana.

    Usa anclaje dinámico en `PubDSK_` para tolerar diferencias de bytes nulos
    entre lectores/cámaras, más regex de respaldo en la cola demográfica para
    soportar variaciones menores entre lotes de impresión de la Registraduría.
    """

    id: DocumentSource = "pdf417_co_legacy"

    def can_parse(self, raw_bytes: bytes) -> bool:
        return HEADER_MARKER in raw_bytes or b"PubDSK" in raw_bytes

    def parse(self, raw_bytes: bytes) -> ExtractedIdentity:
        warnings: list[str] = []

        # Decodificar en latin-1 preserva Ñ y acentos sin reemplazarlos por U+FFFD
        marker_idx = raw_bytes.find(HEADER_MARKER)
        if marker_idx == -1:
            marker_idx = raw_bytes.find(b"PubDSK")

        # En la trama estándar PubDSK_1, AFIS inicia ~22 bytes antes de "PubDSK_1"
        # cuando viene sin prefijo largo de nulos, o con prefijo variable antes del marcador.
        # Normalizamos usando la posición del marcador como ancla confiable.
        # En la trama clásica:
        #   [0..2)   header (02...)
        #   [2..10)  AFIS (8 chars)
        #   [24..32) "PubDSK_1" (8 chars)   <-- anchor clásico = 24
        #   [40..48) ficha (8 chars)
        #   [48..58) cédula (10 digits)
        #   [58..81) primer apellido (23)
        #   [81..104) segundo apellido (23)
        #   [104..127) primer nombre (23)
        #   [127..150) segundo nombre (23)
        #   [151..152) sexo (M/F)
        #   [152..160) fecha nacimiento YYYYMMDD
        #   [160..162) dept / muni (2)
        #   [162..165) muni / dept (3)
        #   [166..168) tipo sangre (O+, A+, etc.)
        if marker_idx >= 24:
            base = marker_idx - 24
            frame_bytes = raw_bytes[base:]
        else:
            # Si viene truncado antes de PubDSK_1, anteponemos relleno para alinear el marcador en 24
            pad = b"\x00" * max(0, 24 - marker_idx)
            frame_bytes = pad + raw_bytes

        text = frame_bytes.decode("latin-1", errors="ignore")

        cod_afis = re.sub(r"\D", "", text[2:10])
        ficha = re.sub(r"\D", "", text[40:48])

        raw_doc = text[48:58]
        doc_digits = re.sub(r"\D", "", raw_doc).lstrip("0")
        if not doc_digits:
            # Fallback: buscar el primer bloque de 7-10 dígitos después de PubDSK_1
            after_marker = text[32:75]
            m_doc = re.search(r"(\d{6,10})", after_marker)
            if m_doc:
                doc_digits = m_doc.group(1).lstrip("0")
                warnings.append("Número de documento ubicado por respaldo; verifica el número.")
            else:
                raise ValueError("No se pudo extraer el número de cédula de la trama PDF417.")

        primer_apellido = _clean_text(text[58:81])
        segundo_apellido = _clean_text(text[81:104])
        primer_nombre = _clean_text(text[104:127])
        segundo_nombre = _clean_text(text[127:150])

        # Localizar bloque demográfico (sexo, fecha nacimiento, DIVIPOLA, RH)
        sexo = ""
        fecha_nacimiento = ""
        cod_dpto = ""
        cod_muni = ""
        tipo_sangre = ""

        tail_window = text[140:210]
        m_demo = DEMOGRAPHIC_RE.search(tail_window)
        if m_demo:
            sexo = m_demo.group(1)
            fecha_nacimiento = _valid_date_iso(m_demo.group(2), m_demo.group(3), m_demo.group(4))
            cod_dpto = m_demo.group(5)
            cod_muni = m_demo.group(6)
            tipo_sangre = m_demo.group(7)
        else:
            # Fallback en posiciones fijas estándar
            cand_sexo = text[151:152].upper()
            if cand_sexo in ("M", "F"):
                sexo = cand_sexo
                fecha_nacimiento = _valid_date_iso(text[152:156], text[156:158], text[158:160])
                cod_dpto = re.sub(r"\D", "", text[160:162])
                cod_muni = re.sub(r"\D", "", text[162:165])
                rh_raw = text[165:170].replace("\x00", "").strip().upper()
                m_rh = re.search(r"([ABO]{1,2}[+-])", rh_raw)
                tipo_sangre = m_rh.group(1) if m_rh else ""
            else:
                # Respaldo por fecha + DIVIPOLA dentro de la ventana final (cuando RH tiene formato atípico)
                m_div = DATE_AND_DIVIPOLA_RE.search(tail_window)
                if m_div:
                    sexo = m_div.group(1)
                    fecha_nacimiento = _valid_date_iso(
                        m_div.group(2), m_div.group(3), m_div.group(4)
                    )
                    cod_dpto = m_div.group(5)
                    cod_muni = m_div.group(6)
                else:
                    m_date = DATE_ONLY_RE.search(tail_window)
                    if m_date:
                        sexo = m_date.group(1)
                        fecha_nacimiento = _valid_date_iso(
                            m_date.group(2), m_date.group(3), m_date.group(4)
                        )
                        warnings.append("Bloque demográfico leído con respaldo; revisa sexo y fecha de nacimiento.")
                    else:
                        warnings.append("No se pudo leer la fecha de nacimiento desde el PDF417.")

        if not fecha_nacimiento:
            warnings.append("Verifica la fecha de nacimiento.")

        depto_nombre, muni_nombre = resolve_divipola(cod_dpto, cod_muni)
        if cod_dpto and not depto_nombre:
            warnings.append(f"Código DIVIPOLA de departamento no catalogado ({cod_dpto}).")
        if cod_muni and not muni_nombre:
            warnings.append(f"Código DIVIPOLA de municipio no catalogado ({cod_dpto}{cod_muni}).")

        # Si el bloque de nombres vino corrido respecto al estándar, advertimos
        if not primer_nombre or not primer_apellido:
            warnings.append("Verifica los nombres y apellidos extraídos.")

        nombres_completos = " ".join(p for p in (primer_nombre, segundo_nombre) if p)
        apellidos_completos = " ".join(p for p in (primer_apellido, segundo_apellido) if p)
        nombre_completo = " ".join(p for p in (nombres_completos, apellidos_completos) if p)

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
            codigoDepartamentoNacimiento=cod_dpto,
            codigoMunicipioNacimiento=cod_muni,
            departamentoNacimiento=depto_nombre,
            municipioNacimiento=muni_nombre,
            tipoSangre=tipo_sangre,
            codAfis=cod_afis,
            ficha=ficha,
            rawWarnings=warnings,
        )
