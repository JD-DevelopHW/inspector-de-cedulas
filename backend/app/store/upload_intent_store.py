from __future__ import annotations

import asyncio
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Literal


IntentStatus = Literal["waiting", "processing", "completed", "cancelled", "expired"]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class UploadIntent:
    token: str
    created_at: datetime
    expires_at: datetime | None
    status: IntentStatus = "waiting"
    session_id: str | None = None
    last_error: str = ""
    attempts: int = 0
    max_attempts: int = 5
    subscribers: list[asyncio.Queue[dict[str, Any]]] = field(default_factory=list)


class UploadIntentStore:
    """Gestiona tokens QR de un solo uso para subir la foto desde el celular."""

    def __init__(self, ttl_seconds: int = 0) -> None:
        self._ttl = timedelta(seconds=ttl_seconds) if ttl_seconds > 0 else None
        self._ttl_seconds = max(0, ttl_seconds)
        self._intents: dict[str, UploadIntent] = {}
        self._lock = asyncio.Lock()

    @property
    def ttl_seconds(self) -> int:
        return self._ttl_seconds

    async def create(self) -> UploadIntent:
        now = _utcnow()
        intent = UploadIntent(
            token=secrets.token_urlsafe(12),
            created_at=now,
            expires_at=(now + self._ttl) if self._ttl is not None else None,
        )
        async with self._lock:
            self._intents[intent.token] = intent
        return intent

    async def get(self, token: str) -> UploadIntent | None:
        async with self._lock:
            intent = self._intents.get(token)
            if intent is None:
                return None
            if (
                intent.expires_at is not None
                and _utcnow() >= intent.expires_at
                and intent.status in ("waiting", "processing")
            ):
                intent.status = "expired"
                self._broadcast_locked(intent, {"event": "expired", "data": {}})
                return intent
            return intent

    async def begin_processing(self, token: str, count_attempt: bool = True) -> tuple[bool, str]:
        """Marca el token como en proceso para evitar subidas duplicadas simultáneas."""
        async with self._lock:
            intent = self._intents.get(token)
            if intent is None:
                return False, "NOT_FOUND"
            if intent.expires_at is not None and _utcnow() >= intent.expires_at:
                intent.status = "expired"
                self._broadcast_locked(intent, {"event": "expired", "data": {}})
                return False, "EXPIRED"
            if intent.status == "completed":
                return False, "ALREADY_USED"
            if intent.status == "cancelled":
                return False, "CANCELLED"
            if intent.status == "processing":
                return False, "PROCESSING"
            if count_attempt and intent.attempts >= intent.max_attempts:
                intent.status = "cancelled"
                return False, "MAX_ATTEMPTS"

            intent.status = "processing"
            if count_attempt:
                intent.attempts += 1
            self._broadcast_locked(
                intent,
                {"event": "processing", "data": {"attempt": max(1, intent.attempts)}},
            )
            return True, "OK"

    async def allow_retry(
        self,
        token: str,
        error_code: str,
        message: str,
        count_attempt: bool = True,
    ) -> None:
        """Permite reintentar en el mismo QR si la foto salió borrosa."""
        async with self._lock:
            intent = self._intents.get(token)
            if intent is None or intent.status != "processing":
                return
            intent.last_error = message
            is_expired = intent.expires_at is not None and _utcnow() >= intent.expires_at
            if (count_attempt and intent.attempts >= intent.max_attempts) or is_expired:
                intent.status = "expired"
                self._broadcast_locked(
                    intent,
                    {"event": "expired", "data": {"code": error_code, "message": message}},
                )
            else:
                intent.status = "waiting"
                self._broadcast_locked(
                    intent,
                    {
                        "event": "scan_error",
                        "data": {
                            "code": error_code,
                            "message": message,
                            "attemptsLeft": max(1, intent.max_attempts - intent.attempts),
                        },
                    },
                )

    async def complete(self, token: str, session_payload: dict[str, Any], processing_ms: int) -> None:
        async with self._lock:
            intent = self._intents.get(token)
            if intent is None:
                return
            intent.status = "completed"
            intent.session_id = str(session_payload.get("id", ""))
            self._broadcast_locked(
                intent,
                {
                    "event": "scan_completed",
                    "data": {"session": session_payload, "processingMs": processing_ms},
                },
            )

    async def cancel(self, token: str) -> bool:
        async with self._lock:
            intent = self._intents.get(token)
            if intent is None:
                return False
            intent.status = "cancelled"
            self._broadcast_locked(intent, {"event": "cancelled", "data": {}})
            self._intents.pop(token, None)
            return True

    async def subscribe(self, token: str) -> tuple[UploadIntent | None, asyncio.Queue[dict[str, Any]] | None]:
        async with self._lock:
            intent = self._intents.get(token)
            if intent is None:
                return None, None
            queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=16)
            intent.subscribers.append(queue)
            return intent, queue

    async def unsubscribe(self, token: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        async with self._lock:
            intent = self._intents.get(token)
            if intent is not None and queue in intent.subscribers:
                intent.subscribers.remove(queue)

    async def sweep_expired(self) -> int:
        now = _utcnow()
        grace = timedelta(seconds=60)
        removed = 0
        async with self._lock:
            for token in list(self._intents.keys()):
                intent = self._intents[token]
                if (
                    intent.expires_at is not None
                    and now >= intent.expires_at
                    and intent.status in ("waiting", "processing")
                ):
                    intent.status = "expired"
                    self._broadcast_locked(intent, {"event": "expired", "data": {}})
                expired_and_old = intent.expires_at is not None and now >= intent.expires_at + grace
                done_and_old = (
                    intent.status in ("completed", "cancelled") and now >= intent.created_at + grace
                )
                if expired_and_old or done_and_old:
                    self._intents.pop(token, None)
                    removed += 1
        return removed

    def _broadcast_locked(self, intent: UploadIntent, payload: dict[str, Any]) -> None:
        for q in list(intent.subscribers):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass
