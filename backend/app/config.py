from __future__ import annotations

import secrets
import socket
import sys
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"


def detect_lan_ip() -> str:
    """Detecta la IP privada principal del PC en la red local (sin enviar paquetes reales)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    finally:
        sock.close()

    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = str(info[4][0])
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                return ip
    except OSError:
        pass

    return "127.0.0.1"


def ensure_api_key(configured_key: str) -> str:
    """Retorna la API key configurada o genera y persiste una en backend/.env."""
    if configured_key and configured_key.strip():
        return configured_key.strip()

    generated = secrets.token_urlsafe(24)
    try:
        if ENV_FILE.exists():
            content = ENV_FILE.read_text(encoding="utf-8")
            lines = content.splitlines()
            replaced = False
            for idx, line in enumerate(lines):
                if line.startswith("API_KEY="):
                    lines[idx] = f"API_KEY={generated}"
                    replaced = True
                    break
            if not replaced:
                lines.append(f"API_KEY={generated}")
            ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
        else:
            ENV_FILE.write_text(f"API_KEY={generated}\n", encoding="utf-8")
    except OSError:
        # Si no se puede escribir .env, igual se mantiene en memoria para la sesión actual
        pass

    return generated


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    host: str = "0.0.0.0"
    port: int = 8000
    lan_ip: str = ""
    api_key: str = ""
    session_ttl_minutes: int = 25
    upload_token_ttl_seconds: int = 180
    max_upload_mb: int = 12
    enable_expedicion_ocr: bool = True
    allow_local_no_auth: bool = False

    def resolved_lan_ip(self) -> str:
        return self.lan_ip.strip() or detect_lan_ip()

    def resolved_api_key(self) -> str:
        self.api_key = ensure_api_key(self.api_key)
        return self.api_key


settings = Settings()
