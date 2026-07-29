"""
FastAPI local server — receives download requests from Chrome extension.
Runs on http://127.0.0.1:PORT in a background daemon thread.
"""

import threading
from typing import Optional

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, HttpUrl

app = FastAPI(title="AudioGrab", version="1.0.0", docs_url=None, redoc_url=None)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],          # Chrome extension origin is dynamic
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

_manager = None   # set by main.py before starting server
_port    = 7478


def set_manager(manager):
    global _manager
    _manager = manager


def get_port() -> int:
    return _port


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/health")
async def health():
    return {"status": "running", "port": _port, "version": "1.0.0"}


class DownloadRequest(BaseModel):
    url: str


@app.post("/download")
async def request_download(req: DownloadRequest):
    if _manager is None:
        return {"error": "Server initializing, please retry"}
    item_id = _manager.add(req.url)
    if item_id is None:
        return {"error": "Invalid or unsupported URL"}
    return {"status": "queued", "id": item_id}


@app.get("/status")
async def status():
    if _manager is None:
        return {"active": 0, "queued": 0, "completed": 0, "items": []}
    return _manager.status_dict()


class RetryRequest(BaseModel):
    id: str


@app.post("/retry")
async def retry_download(req: RetryRequest):
    if _manager is None:
        return {"error": "Server initializing, please retry"}
    ok = _manager.retry(req.id)
    if not ok:
        return {"error": "Item not found or not in a retryable state"}
    return {"status": "queued", "id": req.id}


# ---------------------------------------------------------------------------
# Thread launcher
# ---------------------------------------------------------------------------

def _find_free_port(preferred: int) -> int:
    import socket
    for port in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return preferred  # fallback, will fail loudly


def start(preferred_port: int = 7478) -> int:
    global _port
    _port = _find_free_port(preferred_port)

    def _run():
        uvicorn.run(
            app,
            host="127.0.0.1",
            port=_port,
            log_level="error",
            access_log=False,
        )

    t = threading.Thread(target=_run, daemon=True, name="audiograb-server")
    t.start()
    return _port
