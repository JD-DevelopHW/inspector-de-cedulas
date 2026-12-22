from __future__ import annotations

import io
import pdf417gen
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app import main as app_main
from app.parsers.pdf417_co_legacy import Pdf417ColombiaLegacyParser
from app.vision.image_prep import load_image_bgr
from app.vision.pdf417_decoder import decode_pdf417


def _build_synthetic_reverso_png(include_text: bool = True) -> bytes:
    # Construir trama PubDSK_1 ficticia (sin datos reales)
    buf = bytearray(200)
    buf[0:2] = b"02"
    buf[2:10] = b"30847811"
    buf[24:32] = b"PubDSK_1"
    buf[40:48] = b"16434054"
    buf[48:58] = b"1020304050"
    buf[58:81] = "GOMEZ".ljust(23).encode("latin-1")
    buf[81:104] = "PEÑA".ljust(23).encode("latin-1")
    buf[104:127] = "LAURA".ljust(23).encode("latin-1")
    buf[127:150] = "CAMILA".ljust(23).encode("latin-1")
    buf[151:152] = b"F"
    buf[152:160] = b"19940310"
    buf[160:162] = b"11"
    buf[162:165] = b"001"
    buf[166:168] = b"O+"

    codes = pdf417gen.encode(bytes(buf), columns=13, security_level=4)
    barcode_img = pdf417gen.render_image(codes, scale=3, ratio=3, padding=16).convert("RGB")

    # Simular reverso de cédula amarilla con ambas fechas impresas arriba del PDF417
    canvas_w = max(1000, barcode_img.width + 80)
    canvas_h = barcode_img.height + 260
    card = Image.new("RGB", (canvas_w, canvas_h), (248, 244, 228))

    if include_text:
        draw = ImageDraw.Draw(card)
        try:
            font = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 28)
            font_small = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 18)
        except OSError:
            font = ImageFont.load_default()
            font_small = font
        draw.text((50, 28), "10-MAR-1994", fill=(20, 20, 20), font=font)
        draw.text((50, 62), "FECHA DE NACIMIENTO", fill=(70, 70, 70), font=font_small)
        draw.text((50, 118), "24-ABR-2012 BOGOTA D.C.", fill=(20, 20, 20), font=font)
        draw.text((50, 152), "FECHA Y LUGAR DE EXPEDICION", fill=(70, 70, 70), font=font_small)

    bx = (canvas_w - barcode_img.width) // 2
    card.paste(barcode_img, (bx, 220))

    out = io.BytesIO()
    card.save(out, format="PNG")
    return out.getvalue()


def test_decode_pdf417_image_and_parse_latin1():
    png_bytes = _build_synthetic_reverso_png(include_text=True)
    img_bgr = load_image_bgr(png_bytes)
    decoded = decode_pdf417(img_bgr)
    parser = Pdf417ColombiaLegacyParser()
    assert parser.can_parse(decoded.raw_bytes)
    identity = parser.parse(decoded.raw_bytes)
    assert identity.numero_documento == "1020304050"
    assert identity.segundo_apellido == "PEÑA"
    assert identity.fecha_nacimiento == "1994-03-10"
    assert identity.municipio_nacimiento == "BOGOTÁ D.C."


def test_qr_upload_end_to_end_pipeline():
    client = TestClient(app_main.app)
    headers = {"X-API-Key": app_main.active_api_key}

    prev_ocr = app_main.settings.enable_expedicion_ocr
    app_main.settings.enable_expedicion_ocr = False
    try:
        intent_resp = client.post("/api/upload-intents", headers=headers)
        assert intent_resp.status_code == 200
        token = intent_resp.json()["token"]

        png_bytes = _build_synthetic_reverso_png(include_text=True)
        upload_resp = client.post(
            f"/upload/{token}",
            files={"image": ("cedula.png", png_bytes, "image/png")},
        )
        assert upload_resp.status_code == 200
        assert upload_resp.json()["status"] == "ok"

        # Intentar reusar el mismo QR debe devolver 410
        reuse_resp = client.post(
            f"/upload/{token}",
            files={"image": ("cedula.png", png_bytes, "image/png")},
        )
        assert reuse_resp.status_code == 410
    finally:
        app_main.settings.enable_expedicion_ocr = prev_ocr


def test_decode_rotated_90_degrees():
    png_bytes = _build_synthetic_reverso_png(include_text=False)
    with Image.open(io.BytesIO(png_bytes)) as img:
        rot = img.rotate(90, expand=True)
        out = io.BytesIO()
        rot.save(out, format="PNG")
    img_bgr = load_image_bgr(out.getvalue())
    decoded = decode_pdf417(img_bgr)
    identity = Pdf417ColombiaLegacyParser().parse(decoded.raw_bytes)
    assert identity.numero_documento == "1020304050"
