from __future__ import annotations

import asyncio
import secrets
from datetime import datetime, timedelta, timezone
from typing import Protocol

from app.models import DocumentSource, ExtractedIdentity, ManualSessionFields, SessionRecord


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SessionStore:
    """Almacén temporal en memoria (cero persistencia a disco, cero logs de PII)."""

    def __init__(self, ttl_minutes: int = 25) -> None:
        self._ttl = timedelta(minutes=ttl_minutes)
        self._sessions: dict[str, SessionRecord] = {}
        self._lock = asyncio.Lock()

    async def create(self, source: DocumentSource, identity: ExtractedIdentity) -> SessionRecord:
        now = utcnow()
        session = SessionRecord(
            id=secrets.token_urlsafe(18),
            source=source,
            createdAt=now,
            expiresAt=now + self._ttl,
            identity=identity,
            manual=ManualSessionFields(),
        )
        async with self._lock:
            self._sessions[session.id] = session
        return session

    async def get(self, session_id: str) -> SessionRecord | None:
        async with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return None
            if utcnow() >= session.expires_at:
                self._sessions.pop(session_id, None)
                return None
            return session

    async def patch(
        self,
        session_id: str,
        identity_updates: dict[str, str] | None = None,
        manual_updates: dict[str, str | dict[str, str]] | None = None,
        renew_ttl: bool = False,
    ) -> SessionRecord | None:
        async with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return None
            if utcnow() >= session.expires_at:
                self._sessions.pop(session_id, None)
                return None

            if identity_updates:
                allowed = set(ExtractedIdentity.model_fields.keys())
                alias_map = {
                    field.alias: name
                    for name, field in ExtractedIdentity.model_fields.items()
                    if field.alias
                }
                current_identity = session.identity.model_dump()
                for key, value in identity_updates.items():
                    target = alias_map.get(key, key)
                    if target in allowed and isinstance(value, str):
                        current_identity[target] = value.strip()

                # Recalcular nombres combinados si cambiaron partes individuales
                p_nom = current_identity.get("primer_nombre", "")
                s_nom = current_identity.get("segundo_nombre", "")
                p_ape = current_identity.get("primer_apellido", "")
                s_ape = current_identity.get("segundo_apellido", "")
                if any(
                    k in identity_updates
                    for k in ("primerNombre", "segundoNombre", "primer_nombre", "segundo_nombre")
                ):
                    current_identity["nombres_completos"] = " ".join(x for x in (p_nom, s_nom) if x)
                if any(
                    k in identity_updates
                    for k in ("primerApellido", "segundoApellido", "primer_apellido", "segundo_apellido")
                ):
                    current_identity["apellidos_completos"] = " ".join(x for x in (p_ape, s_ape) if x)
                if any(
                    k in identity_updates
                    for k in (
                        "primerNombre",
                        "segundoNombre",
                        "primerApellido",
                        "segundoApellido",
                        "primer_nombre",
                        "segundo_nombre",
                        "primer_apellido",
                        "segundo_apellido",
                    )
                ):
                    current_identity["nombre_completo"] = " ".join(
                        x for x in (p_nom, s_nom, p_ape, s_ape) if x
                    )
                session.identity = ExtractedIdentity.model_validate(current_identity)

            if manual_updates:
                allowed = set(ManualSessionFields.model_fields.keys())
                alias_map = {
                    field.alias: name
                    for name, field in ManualSessionFields.model_fields.items()
                    if field.alias
                }
                current_manual = session.manual.model_dump()
                for key, value in manual_updates.items():
                    target = alias_map.get(key, key)
                    if target not in allowed:
                        continue
                    if target == "campos_personalizados" and isinstance(value, dict):
                        cleaned = {
                            str(k).strip(): str(v).strip()
                            for k, v in value.items()
                            if str(k).strip()
                        }
                        current_manual["campos_personalizados"] = cleaned
                    elif isinstance(value, str):
                        current_manual[target] = value.strip()
                session.manual = ManualSessionFields.model_validate(current_manual)

            if renew_ttl:
                session.expires_at = utcnow() + self._ttl

            self._sessions[session_id] = session
            return session

    async def delete(self, session_id: str) -> bool:
        async with self._lock:
            return self._sessions.pop(session_id, None) is not None

    async def sweep_expired(self) -> int:
        now = utcnow()
        async with self._lock:
            expired_ids = [sid for sid, rec in self._sessions.items() if now >= rec.expires_at]
            for sid in expired_ids:
                self._sessions.pop(sid, None)
            return len(expired_ids)

    async def active_count(self) -> int:
        async with self._lock:
            return len(self._sessions)


class DocumentParser(Protocol):
    id: DocumentSource

    def can_parse(self, raw_bytes: bytes) -> bool: ...

    def parse(self, raw_bytes: bytes) -> ExtractedIdentity: ...
