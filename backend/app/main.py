from __future__ import annotations

import asyncio
import io
import json
import secrets
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import segno
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse

from app.config import settings
from app.models import (
    HealthResponse,
    ScanResponse,
    SessionPatchRequest,
    SessionRecord,
    UploadIntentResponse,
)
from app.parsers.base import ParserRegistry, UnsupportedDocumentError
from app.parsers.mrz_co_digital import MrzColombiaDigitalParserStub
from app.parsers.pdf417_co_legacy import Pdf417ColombiaLegacyParser
from app.store.session_store import SessionStore
from app.store.upload_intent_store import UploadIntentStore
from app.vision.cedula_azul_ocr import DigitalIdNotReadableError, extract_cedula_azul
from app.vision.expedicion_ocr import extract_expedicion
from app.vision.image_prep import InvalidImageError, load_image_bgr
from app.vision.pdf417_decoder import Pdf417NotFoundError, decode_pdf417


if getattr(sys, "frozen", False):
    APP_DIR = Path(getattr(sys, "_MEIPASS")) / "app"
else:
    APP_DIR = Path(__file__).resolve().parent
UPLOAD_HTML_TEMPLATE = (APP_DIR / "static" / "upload.html").read_text(encoding="utf-8")

parser_registry = ParserRegistry(
    [
        Pdf417ColombiaLegacyParser(),
        MrzColombiaDigitalParserStub(),
    ]
)

session_store = SessionStore(ttl_minutes=settings.session_ttl_minutes)
upload_intent_store = UploadIntentStore(ttl_seconds=settings.upload_token_ttl_seconds)
active_api_key = settings.resolved_api_key()


def _make_qr_svg(url: str) -> str:
    # omitsize=True obliga a segno a incluir viewBox para que escale completo sin recortarse
    qr = segno.make(url, error="m")
    buf = io.BytesIO()
    qr.save(
        buf,
        kind="svg",
        scale=1,
        border=4,
        omitsize=True,
        light="#ffffff",
        dark="#000000",
        xmldecl=False,
    )
    return buf.getvalue().decode("utf-8")


async def _sweep_loop() -> None:
    while True:
        await asyncio.sleep(30)
        await session_store.sweep_expired()
        await upload_intent_store.sweep_expired()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    task = asyncio.create_task(_sweep_loop())
    lan_ip = settings.resolved_lan_ip()
    print("=" * 60)
    print(" Analizador de Cédulas iniciado (sin logs de datos personales)")
    print(f" URL local (extensión):  http://127.0.0.1:{settings.port}")
    print(f" URL Wi-Fi (celular QR): http://{lan_ip}:{settings.port}")
    print(f" API Key (pegar en extensión): {active_api_key}")
    print(f" TTL sesión cliente: {settings.session_ttl_minutes} min")
    print("=" * 60)
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="Analizador de Cédulas — Backend Local",
    version="0.1.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^(chrome-extension://.*|http://127\.0\.0\.1(:\d+)?|http://localhost(:\d+)?)$",
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key"],
)


def verify_api_key(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> None:
    client_host = request.client.host if request.client else ""
    if settings.allow_local_no_auth and client_host in ("127.0.0.1", "::1"):
        return
    if not x_api_key or not secrets.compare_digest(x_api_key, active_api_key):
        raise HTTPException(status_code=401, detail="API Key inválida o ausente.")


async def _process_image_bytes(raw_bytes: bytes, doc_type: str = "auto") -> tuple[SessionRecord, int]:
    """Decodifica cédula amarilla (PDF417 + OCR) o cédula azul/digital (OCR frente / MRZ respaldo)."""
    started = time.perf_counter()
    normalized_type = doc_type.strip().lower()
    if normalized_type not in ("auto", "amarilla", "azul"):
        normalized_type = "auto"

    def _run_amarilla(image_bgr: Any) -> tuple[str, Any]:
        decoded = decode_pdf417(image_bgr)
        source, identity = parser_registry.parse(decoded.raw_bytes)
        if settings.enable_expedicion_ocr:
            ocr_res = extract_expedicion(
                image_bgr=image_bgr,
                fecha_nacimiento_iso=identity.fecha_nacimiento,
                barcode_position=decoded.position,
                rotation_applied_deg=decoded.rotation_applied_deg,
            )
            identity.fecha_expedicion = ocr_res.fecha_expedicion
            identity.lugar_expedicion = ocr_res.lugar_expedicion
            identity.expedicion_confidence = ocr_res.confidence
            identity.expedicion_warning = ocr_res.warning
        return source, identity

    def _run_pipeline() -> tuple[str, Any]:
        image_bgr = load_image_bgr(raw_bytes)
        if normalized_type == "azul":
            return "mrz_co_digital", extract_cedula_azul(image_bgr)
        if normalized_type == "amarilla":
            return _run_amarilla(image_bgr)

        # Modo auto: intenta PDF417 (amarilla) y si no existe hace fallback a cédula azul
        try:
            return _run_amarilla(image_bgr)
        except Pdf417NotFoundError:
            return "mrz_co_digital", extract_cedula_azul(image_bgr)

    source, identity = await asyncio.to_thread(_run_pipeline)
    session = await session_store.create(source=source, identity=identity)  # type: ignore[arg-type]
    processing_ms = int((time.perf_counter() - started) * 1000)
    return session, processing_ms


async def _read_upload_limited(upload: UploadFile) -> bytes:
    max_bytes = settings.max_upload_mb * 1024 * 1024
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(1024 * 256)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"La imagen supera el límite permitido ({settings.max_upload_mb} MB).",
            )
        chunks.append(chunk)
    return b"".join(chunks)


@app.get("/api/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        lanIp=settings.resolved_lan_ip(),
        port=settings.port,
        ttlMinutes=settings.session_ttl_minutes,
        uploadTokenTtlSeconds=settings.upload_token_ttl_seconds,
        ocrEnabled=settings.enable_expedicion_ocr,
    )


@app.post("/api/upload-intents", response_model=UploadIntentResponse, dependencies=[Depends(verify_api_key)])
async def create_upload_intent() -> UploadIntentResponse:
    intent = await upload_intent_store.create()
    lan_ip = settings.resolved_lan_ip()
    url = f"http://{lan_ip}:{settings.port}/upload/{intent.token}"
    qr_svg = _make_qr_svg(url)
    return UploadIntentResponse(
        token=intent.token,
        url=url,
        qrSvg=qr_svg,
        expiresAt=intent.expires_at,
        ttlSeconds=upload_intent_store.ttl_seconds,
    )


@app.get("/api/upload-intents/{token}/events", dependencies=[Depends(verify_api_key)])
async def upload_intent_events(token: str, request: Request):
    intent, queue = await upload_intent_store.subscribe(token)
    if intent is None or queue is None:
        raise HTTPException(status_code=404, detail="Enlace QR no encontrado o expirado.")

    async def event_stream():
        try:
            initial = {
                "status": intent.status,
                "expiresAt": intent.expires_at.isoformat() if intent.expires_at else None,
            }
            yield f"event: ready\ndata: {json.dumps(initial)}\n\n"
            if intent.status in ("completed", "expired", "cancelled"):
                return

            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    ev_name = msg["event"]
                    ev_data = json.dumps(msg.get("data", {}), default=str)
                    yield f"event: {ev_name}\ndata: {ev_data}\n\n"
                    if ev_name in ("scan_completed", "expired", "cancelled"):
                        break
                except asyncio.TimeoutError:
                    current = await upload_intent_store.get(token)
                    if current is None or current.status == "expired":
                        yield "event: expired\ndata: {}\n\n"
                        break
                    yield ": keepalive\n\n"
        finally:
            await upload_intent_store.unsubscribe(token, queue)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.delete("/api/upload-intents/{token}", dependencies=[Depends(verify_api_key)])
async def cancel_upload_intent(token: str) -> dict[str, bool]:
    cancelled = await upload_intent_store.cancel(token)
    return {"cancelled": cancelled}


@app.get("/upload/{token}", response_class=HTMLResponse)
async def mobile_upload_page(token: str):
    intent = await upload_intent_store.get(token)
    if intent is None or intent.status in ("completed", "cancelled", "expired"):
        expired_html = (
            "<!doctype html><html lang='es'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>Enlace no disponible</title>"
            "<style>body{font-family:system-ui,sans-serif;background:#f4f6fb;display:flex;"
            "align-items:center;justify-content:center;min-height:100dvh;margin:0;padding:16px}"
            ".c{max-width:400px;background:#fff;padding:24px;border-radius:16px;"
            "border:1px solid #e5e7eb;text-align:center}h1{font-size:1.15rem;margin:0 0 8px}"
            "p{color:#6b7280;margin:0;font-size:.95rem}</style></head>"
            "<body><div class='c'><h1>Enlace expirado o ya utilizado</h1>"
            "<p>Genera un nuevo código QR desde el panel en el computador.</p></div></body></html>"
        )
        return HTMLResponse(content=expired_html, status_code=410)

    html = UPLOAD_HTML_TEMPLATE.replace("__UPLOAD_TOKEN__", token)
    return HTMLResponse(content=html, status_code=200)


@app.post("/upload/{token}")
async def mobile_upload_submit(
    token: str,
    image: UploadFile = File(...),
    doc_type: str = Form(default="auto"),
    live_frame: str = Form(default="0"),
):
    is_live = live_frame.strip() in ("1", "true", "True")
    ok, reason = await upload_intent_store.begin_processing(token, count_attempt=not is_live)
    if not ok:
        if reason in ("EXPIRED", "ALREADY_USED", "CANCELLED"):
            raise HTTPException(status_code=410, detail="Este enlace QR ya expiró o fue utilizado.")
        if reason == "PROCESSING":
            raise HTTPException(status_code=409, detail="Ya se está procesando un fotograma para este QR.")
        raise HTTPException(status_code=404, detail="Enlace QR inválido.")

    raw_bytes = await _read_upload_limited(image)
    try:
        session, processing_ms = await _process_image_bytes(raw_bytes, doc_type=doc_type)
    except InvalidImageError as exc:
        await upload_intent_store.allow_retry(token, "IMAGE_INVALID", str(exc), count_attempt=not is_live)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (Pdf417NotFoundError, DigitalIdNotReadableError) as exc:
        await upload_intent_store.allow_retry(token, "PDF417_NOT_FOUND", str(exc), count_attempt=not is_live)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except UnsupportedDocumentError as exc:
        await upload_intent_store.allow_retry(token, "UNSUPPORTED_DOCUMENT", str(exc), count_attempt=not is_live)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception:
        await upload_intent_store.allow_retry(
            token,
            "PROCESSING_ERROR",
            "No se pudo procesar la foto. Intenta nuevamente.",
            count_attempt=not is_live,
        )
        raise HTTPException(status_code=500, detail="Error procesando la imagen.")

    payload = session.model_dump(mode="json", by_alias=True)
    await upload_intent_store.complete(token, payload, processing_ms)
    return JSONResponse(
        content={"status": "ok", "processingMs": processing_ms},
        status_code=200,
    )


@app.post("/api/scan", response_model=ScanResponse, dependencies=[Depends(verify_api_key)])
async def scan_direct(
    image: UploadFile = File(...),
    doc_type: str = Form(default="auto"),
) -> ScanResponse:
    raw_bytes = await _read_upload_limited(image)
    try:
        session, processing_ms = await _process_image_bytes(raw_bytes, doc_type=doc_type)
    except InvalidImageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (Pdf417NotFoundError, DigitalIdNotReadableError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except UnsupportedDocumentError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ScanResponse(session=session, processingMs=processing_ms)


@app.get("/api/sessions/{session_id}", response_model=SessionRecord, dependencies=[Depends(verify_api_key)])
async def get_session(session_id: str) -> SessionRecord:
    session = await session_store.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="La sesión expiró o no existe.")
    return session


@app.patch("/api/sessions/{session_id}", response_model=SessionRecord, dependencies=[Depends(verify_api_key)])
async def patch_session(session_id: str, body: SessionPatchRequest) -> SessionRecord:
    session = await session_store.patch(
        session_id=session_id,
        identity_updates=body.identity,
        manual_updates=body.manual,
        renew_ttl=body.renew_ttl,
    )
    if session is None:
        raise HTTPException(status_code=404, detail="La sesión expiró o no existe.")
    return session


@app.delete("/api/sessions/{session_id}", dependencies=[Depends(verify_api_key)])
async def delete_session(session_id: str) -> dict[str, bool]:
    deleted = await session_store.delete(session_id)
    return {"deleted": deleted}
