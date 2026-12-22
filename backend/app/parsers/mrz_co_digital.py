from __future__ import annotations

from app.models import DocumentSource, ExtractedIdentity


class MrzColombiaDigitalParserStub:
    """Placeholder para Fase 2: cédula digital / policarbonato colombiana (MRZ TD1).

    La cédula digital reemplaza el PDF417 por una zona MRZ TD1 (3 líneas × 30 caracteres)
    en el reverso, que podrá leerse reutilizando RapidOCR ya integrado.
    """

    id: DocumentSource = "mrz_co_digital"

    def can_parse(self, raw_bytes: bytes) -> bool:
        return False

    def parse(self, raw_bytes: bytes) -> ExtractedIdentity:
        raise NotImplementedError("Soporte para cédula digital (MRZ) planificado para Fase 2.")
