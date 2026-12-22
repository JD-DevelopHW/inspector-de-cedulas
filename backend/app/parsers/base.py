from __future__ import annotations

from app.models import ExtractedIdentity
from app.store.session_store import DocumentParser


class UnsupportedDocumentError(ValueError):
    """Se lanza cuando el código leído no corresponde a un formato soportado."""


class ParserRegistry:
    """Registro extensible de parsers (PDF417 legado hoy, MRZ digital en Fase 2)."""

    def __init__(self, parsers: list[DocumentParser]) -> None:
        self._parsers = parsers

    def parse(self, raw_bytes: bytes) -> tuple[str, ExtractedIdentity]:
        for parser in self._parsers:
            if parser.can_parse(raw_bytes):
                return parser.id, parser.parse(raw_bytes)
        raise UnsupportedDocumentError(
            "El código PDF417 leído no coincide con la estructura de la cédula colombiana (PubDSK_1)."
        )
