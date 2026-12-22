from __future__ import annotations

from app.vision.expedicion_ocr import parse_expedicion_from_lines


def test_picks_expedicion_and_never_birth_date():
    lines = [
        "FECHA DE NACIMIENTO",
        "15-MAY-1990",
        "MEDELLIN (ANTIOQUIA)",
        "ESTATURA 1.72 G.S. RH O+ SEXO M",
        "22-JUN-2008 BOGOTA D.C.",
        "FECHA Y LUGAR DE EXPEDICION",
    ]
    res = parse_expedicion_from_lines(lines, fecha_nacimiento_iso="1990-05-15")
    assert res.fecha_expedicion == "2008-06-22"
    assert "BOGOTA" in res.lugar_expedicion
    assert res.confidence == "high"


def test_handles_place_on_next_line_and_set_abbreviation():
    lines = [
        "FECHA DE NACIMIENTO 10-ENE-1995",
        "FECHA Y LUGAR DE EXPEDICION",
        "18-SET-2013",
        "CALI",
    ]
    res = parse_expedicion_from_lines(lines, fecha_nacimiento_iso="1995-01-10")
    assert res.fecha_expedicion == "2013-09-18"
    assert res.lugar_expedicion == "CALI"
    assert res.confidence == "high"


def test_ignores_only_birth_date_when_expedicion_missing():
    lines = [
        "FECHA DE NACIMIENTO",
        "15-MAY-1990",
    ]
    res = parse_expedicion_from_lines(lines, fecha_nacimiento_iso="1990-05-15")
    assert res.fecha_expedicion == ""
    assert res.confidence == "low"


def test_handles_fused_date_and_ocr_digit_confusion():
    lines = [
        "150CT2014 MEDELLIN",
        "FECHA Y LUGAR DE EXPEDICION",
    ]
    res = parse_expedicion_from_lines(lines, fecha_nacimiento_iso="1995-03-10")
    assert res.fecha_expedicion == "2014-10-15"
    assert res.lugar_expedicion == "MEDELLIN"
    assert res.confidence == "high"
