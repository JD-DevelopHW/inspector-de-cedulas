from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest

from app.models import ExtractedIdentity
from app.store.session_store import SessionStore, utcnow
from app.store.upload_intent_store import UploadIntentStore


@pytest.mark.asyncio
async def test_session_store_create_patch_delete():
    store = SessionStore(ttl_minutes=15)
    identity = ExtractedIdentity(
        numeroDocumento="1020304050",
        primerNombre="ANA",
        primerApellido="GOMEZ",
        nombreCompleto="ANA GOMEZ",
    )
    sess = await store.create("pdf417_co_legacy", identity)
    assert await store.get(sess.id) is not None

    patched = await store.patch(
        sess.id,
        identity_updates={"primerNombre": "LAURA"},
        manual_updates={"telefono": "3001234567", "correo": "laura@example.com"},
    )
    assert patched is not None
    assert patched.identity.primer_nombre == "LAURA"
    assert patched.identity.nombre_completo == "LAURA GOMEZ"
    assert patched.manual.telefono == "3001234567"

    assert await store.delete(sess.id) is True
    assert await store.get(sess.id) is None


@pytest.mark.asyncio
async def test_session_store_expiration_sweep():
    store = SessionStore(ttl_minutes=15)
    sess = await store.create(
        "manual",
        ExtractedIdentity(numeroDocumento="123456"),
    )
    # Simular expiración
    sess.expires_at = utcnow() - timedelta(seconds=1)
    assert await store.get(sess.id) is None


@pytest.mark.asyncio
async def test_upload_intent_one_time_and_retry():
    intents = UploadIntentStore(ttl_seconds=0)
    intent = await intents.create()
    assert intent.expires_at is None
    assert await intents.sweep_expired() == 0
    _, q = await intents.subscribe(intent.token)
    assert q is not None

    ok, reason = await intents.begin_processing(intent.token)
    assert ok is True and reason == "OK"

    # Error recuperable (foto borrosa) permite reintentar
    await intents.allow_retry(intent.token, "PDF417_NOT_FOUND", "Foto borrosa")
    ev1 = await asyncio.wait_for(q.get(), timeout=1.0)
    ev2 = await asyncio.wait_for(q.get(), timeout=1.0)
    assert ev1["event"] == "processing"
    assert ev2["event"] == "scan_error"

    ok2, _ = await intents.begin_processing(intent.token)
    assert ok2 is True

    await intents.complete(intent.token, {"id": "sess-1"}, 250)
    ev3 = await asyncio.wait_for(q.get(), timeout=1.0)
    ev4 = await asyncio.wait_for(q.get(), timeout=1.0)
    assert ev3["event"] == "processing"
    assert ev4["event"] == "scan_completed"

    # No permite reusar el QR ya completado
    ok3, reason3 = await intents.begin_processing(intent.token)
    assert ok3 is False and reason3 == "ALREADY_USED"


@pytest.mark.asyncio
async def test_upload_intent_live_frames_do_not_exhaust_attempts():
    intents = UploadIntentStore(ttl_seconds=0)
    intent = await intents.create()

    # Simular 8 fotogramas en vivo seguidos sin éxito (max_attempts=5 no debe cancelar el QR)
    for _ in range(8):
        ok, reason = await intents.begin_processing(intent.token, count_attempt=False)
        assert ok is True and reason == "OK"
        await intents.allow_retry(intent.token, "PDF417_NOT_FOUND", "Desenfocado", count_attempt=False)

    assert intent.status == "waiting"
    assert intent.attempts == 0

    ok_final, _ = await intents.begin_processing(intent.token, count_attempt=False)
    assert ok_final is True
    await intents.complete(intent.token, {"id": "sess-live"}, 180)
    assert intent.status == "completed"
