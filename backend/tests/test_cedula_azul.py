from __future__ import annotations

import io
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app import main as app_main
from app.parsers.mrz_co_digital import MrzColombiaDigitalParserStub, parse_td1_mrz_lines
from app.vision.cedula_azul_ocr import parse_cedula_azul_lines


def test_parse_cedula_azul_front_lines():
    lines = [
        "REPUBLICA DE COLOMBIA",
        "CEDULA DE CIUDADANIA",
        "NUIP",
        "1.020.304.050",
        "APELLIDOS",
        "GOMEZ PEÑA",
        "NOMBRES",
        "LAURA CAMILA",
        "FECHA DE NACIMIENTO",
        "10 MAR 1994",
        "LUGAR DE NACIMIENTO",
        "BOGOTA D.C.",
        "FECHA DE EXPEDICION",
        "15 JUN 2023",
        "LUGAR DE EXPEDICION",
        "MEDELLIN",
        "FECHA DE EXPIRACION",
        "15 JUN 2033",
    ]
    res = parse_cedula_azul_lines(lines)
    assert res.numero_documento == "1020304050"
    assert res.primer_apellido == "GOMEZ"
    assert res.segundo_apellido == "PEÑA"
    assert res.primer_nombre == "LAURA"
    assert res.segundo_nombre == "CAMILA"
    assert res.nombre_completo == "LAURA CAMILA GOMEZ PEÑA"
    assert res.fecha_nacimiento == "1994-03-10"
    assert res.municipio_nacimiento == "BOGOTA D.C"
    assert res.departamento_nacimiento == "BOGOTÁ D.C."
    assert res.fecha_expedicion == "2023-06-15"
    assert res.lugar_expedicion == "MEDELLIN"
    assert res.expedicion_confidence == "high"


def test_parse_cedula_azul_infers_expedicion_from_expiration():
    lines = [
        "NUIP 79888999",
        "APELLIDOS",
        "ROJAS DIAZ",
        "NOMBRES",
        "CARLOS",
        "FECHA DE NACIMIENTO",
        "20/05/1980",
        "FECHA DE EXPIRACION",
        "10/08/2032",
    ]
    res = parse_cedula_azul_lines(lines)
    assert res.numero_documento == "79888999"
    assert res.fecha_nacimiento == "1980-05-20"
    assert res.fecha_expedicion == "2022-08-10"


def test_parse_cedula_azul_city_with_department_in_parentheses():
    lines = [
        "NUIP 1020304050",
        "APELLIDOS",
        "PEREZ GOMEZ",
        "NOMBRES",
        "JUAN",
        "FECHA DE NACIMIENTO",
        "10 MAR 1994",
        "LUGAR DE NACIMIENTO",
        "MEDELLIN (ANTIOQUIA)",
        "FECHA DE EXPEDICION",
        "15 JUN 2023",
    ]
    res = parse_cedula_azul_lines(lines)
    assert "MEDELLIN" in res.municipio_nacimiento
    assert res.departamento_nacimiento == "ANTIOQUIA"


def test_mrz_td1_fallback_parser():
    l1 = "ICCOL102030405<0<<<<<<<<<<<<<<"
    l2 = "9403101F3306158COL<<<<<<<<<<<6"
    l3 = "GOMEZ<PENA<<LAURA<CAMILA<<<<<<"
    res = parse_td1_mrz_lines(l1, l2, l3)
    assert res.numero_documento == "102030405"
    assert res.primer_apellido == "GOMEZ"
    assert res.segundo_apellido == "PENA"
    assert res.primer_nombre == "LAURA"
    assert res.segundo_nombre == "CAMILA"
    assert res.fecha_nacimiento == "1994-03-10"
    assert res.sexo == "F"

    stub = MrzColombiaDigitalParserStub()
    raw = f"{l1}\n{l2}\n{l3}".encode("latin-1")
    assert stub.can_parse(raw) is True
    assert stub.parse(raw).fecha_nacimiento == "1994-03-10"


def _build_synthetic_cedula_azul_png() -> bytes:
    img = Image.new("RGB", (1100, 700), (236, 244, 252))
    draw = ImageDraw.Draw(img)
    try:
        font_title = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 24)
        font_val = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 26)
        font_lbl = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 18)
    except OSError:
        font_title = font_val = font_lbl = ImageFont.load_default()

    draw.text((60, 35), "REPUBLICA DE COLOMBIA - CEDULA DE CIUDADANIA", fill=(15, 45, 90), font=font_title)
    draw.text((60, 100), "NUIP", fill=(70, 80, 95), font=font_lbl)
    draw.text((60, 126), "1.020.304.050", fill=(15, 15, 15), font=font_val)
    draw.text((60, 185), "APELLIDOS", fill=(70, 80, 95), font=font_lbl)
    draw.text((60, 212), "GOMEZ MARIN", fill=(15, 15, 15), font=font_val)
    draw.text((60, 270), "NOMBRES", fill=(70, 80, 95), font=font_lbl)
    draw.text((60, 297), "LAURA CAMILA", fill=(15, 15, 15), font=font_val)
    draw.text((60, 360), "FECHA DE NACIMIENTO", fill=(70, 80, 95), font=font_lbl)
    draw.text((60, 387), "10 MAR 1994", fill=(15, 15, 15), font=font_val)
    draw.text((60, 455), "FECHA DE EXPEDICION", fill=(70, 80, 95), font=font_lbl)
    draw.text((60, 482), "15 JUN 2023", fill=(15, 15, 15), font=font_val)
    draw.text((420, 455), "LUGAR DE EXPEDICION", fill=(70, 80, 95), font=font_lbl)
    draw.text((420, 482), "MEDELLIN", fill=(15, 15, 15), font=font_val)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_scan_endpoint_cedula_azul_e2e(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    client = TestClient(app_main.app)
    headers = {"X-API-Key": app_main.active_api_key}
    png_bytes = _build_synthetic_cedula_azul_png()

    resp = client.post(
        "/api/scan",
        headers=headers,
        files={"image": ("azul.png", png_bytes, "image/png")},
        data={"doc_type": "azul"},
    )
    assert resp.status_code == 200
    data = resp.json()["session"]
    assert data["source"] == "mrz_co_digital"
    ident = data["identity"]
    assert ident["numeroDocumento"] == "1020304050"
    assert ident["primerNombre"] == "LAURA"
    assert ident["primerApellido"] == "GOMEZ"
    assert ident["fechaNacimiento"] == "1994-03-10"
    assert ident["fechaExpedicion"] == "2023-06-15"
    assert "MEDELLIN" in ident["lugarExpedicion"]
