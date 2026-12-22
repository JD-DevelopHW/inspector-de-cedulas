from __future__ import annotations

import os
import uvicorn

os.environ.setdefault("OPENVINO_TELEMETRY_OPT_IN", "0")

from app.config import settings
from app.main import app


if __name__ == "__main__":
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        access_log=False,
        log_level="warning",
    )
