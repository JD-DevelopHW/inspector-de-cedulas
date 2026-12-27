from __future__ import annotations

import pytest

from app.parsers.base import ParserRegistry, UnsupportedDocumentError
from app.parsers.pdf417_co_legacy import Pdf417ColombiaLegacyParser


def build_pubdsk_frame(
    *,
    doc: str = "1020304050",
    apellido1: str = "GONZALEZ",
    apellido2: str = "PEÑA",
    nombre1: str = "MARIA",
    nombre2: str = "CAMILA",
    sexo: str = "F",
    fecha_nac: str = "19920514",
    dpto: str = "11",
    muni: str = "001",
    rh: str = "O+",
    leading_nulls: int = 0,
) -> bytes:
    buf = bytearray(200)
    buf[0:2] = b"02"
    buf[2:10] = b"30847811"
    buf[24:32] = b"PubDSK_1"
    buf[40:48] = b"16434054"
    buf[48:58] = doc.zfill(10).encode("latin-1")
    buf[58:81] = apellido1.ljust(23).encode("latin-1")
    buf[81:104] = apellido2.ljust(23).encode("latin-1")
    buf[104:127] = nombre1.ljust(23).encode("latin-1")
    buf[127:150] = nombre2.ljust(23).encode("latin-1")
    buf[151:152] = sexo.encode("latin-1")
    buf[152:160] = fecha_nac.encode("latin-1")
    buf[160:162] = dpto.encode("latin-1")
    buf[162:165] = muni.encode("latin-1")
    buf[166 : 166 + len(rh)] = rh.encode("latin-1")
    return (b"\x00" * leading_nulls) + bytes(buf)


def test_parse_standard_frame_with_enye():
    parser = Pdf417ColombiaLegacyParser()
    raw = build_pubdsk_frame(
        doc="0051907053",
        apellido1="MUÑOZ",
        apellido2="MARIN",
        nombre1="JUAN",
        nombre2="PABLO",
        sexo="M",
        fecha_nac="19850128",
        dpto="01",
        muni="001",
        rh="A+",
    )
    assert parser.can_parse(raw)
    res = parser.parse(raw)
    assert res.numero_documento == "51907053"
    assert res.primer_apellido == "MUÑOZ"
    assert res.segundo_apellido == "MARIN"
    assert res.primer_nombre == "JUAN"
    assert res.segundo_nombre == "PABLO"
    assert res.nombre_completo == "JUAN PABLO MUÑOZ MARIN"
    assert res.sexo == "M"
    assert res.fecha_nacimiento == "1985-01-28"
    assert res.departamento_nacimiento == "ANTIOQUIA"
    assert res.municipio_nacimiento == "MEDELLÍN"
    assert res.tipo_sangre == "A+"


def test_parse_with_extra_leading_nulls():
    parser = Pdf417ColombiaLegacyParser()
    raw = build_pubdsk_frame(leading_nulls=17, dpto="16", muni="001")
    res = parser.parse(raw)
    assert res.numero_documento == "1020304050"
    assert res.segundo_apellido == "PEÑA"
    assert res.departamento_nacimiento == "BOGOTÁ D.C."
    assert res.municipio_nacimiento == "BOGOTÁ D.C."


def test_parse_single_name_and_single_surname():
    parser = Pdf417ColombiaLegacyParser()
    raw = build_pubdsk_frame(apellido1="ROJAS", apellido2="", nombre1="SOFIA", nombre2="")
    res = parser.parse(raw)
    assert res.nombres_completos == "SOFIA"
    assert res.apellidos_completos == "ROJAS"
    assert res.nombre_completo == "SOFIA ROJAS"


def test_registry_rejects_non_colombian_code():
    registry = ParserRegistry([Pdf417ColombiaLegacyParser()])
    with pytest.raises(UnsupportedDocumentError):
        registry.parse(b"SOME_OTHER_PDF417_PAYLOAD")


def test_parse_divipola_when_rh_is_missing():
    parser = Pdf417ColombiaLegacyParser()
    raw = build_pubdsk_frame(dpto="01", muni="001", rh="")
    res = parser.parse(raw)
    assert res.departamento_nacimiento == "ANTIOQUIA"
    assert res.municipio_nacimiento == "MEDELLÍN"
