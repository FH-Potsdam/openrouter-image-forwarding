"""A tiny fake OpenRouter API used by the browser tests.

server.js is started with OPENROUTER_BASE_URL pointing here, so the full
browser -> server.js -> "OpenRouter" chain runs without network or credits.

Each POST to /chat/completions is classified by what server.js sends:
  image    – body has modalities: ["image"]          (/api/generate-image)
  i2p      – system prompt from /api/image-to-prompt
  improve  – system prompt from /api/improve-prompt
  chat     – anything else                            (/api/chat)
GET /models is "models".

Tests change a response with `mock.on(kind, ...)` and inspect what was
forwarded with `mock.last(kind)` / `mock.calls(kind)`.
"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# 2x2 orange PNG
TINY_PNG_B64 = "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAACXBIWXMAAAPoAAAD6AG1e1JrAAAAEklEQVR4nGP4lab8K02ZAUIBAC2+Bg3mRBBeAAAAAElFTkSuQmCC"
TINY_PNG_DATA_URL = f"data:image/png;base64,{TINY_PNG_B64}"

DEFAULT_MODELS = [
    {"id": "openai/gpt-4o", "name": "GPT-4o",
     "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]}},
    {"id": "openai/gpt-4o-mini", "name": "GPT-4o mini",
     "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]}},
    {"id": "acme/text-only", "name": "Acme Text",
     "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]}},
    {"id": "acme/painter", "name": "Acme Painter",
     "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["image", "text"]}},
]


def sse(*chunks: str, done: bool = True) -> dict:
    """Response spec for a streamed completion made of the given text chunks."""
    events = [{"choices": [{"delta": {"content": c}, "index": 0}]} for c in chunks]
    if done:
        events.append("[DONE]")
    return {"sse": events}


def error(status: int, message: str) -> dict:
    return {"status": status, "json": {"error": {"code": status, "message": message}}}


def image_response(url: str = TINY_PNG_DATA_URL) -> dict:
    return {"json": {"choices": [{"message": {
        "role": "assistant", "content": "",
        "images": [{"type": "image_url", "image_url": {"url": url}}],
    }}]}}


DEFAULTS = {
    "models": {"json": {"data": DEFAULT_MODELS}},
    "chat": sse("Hello ", "**world**"),
    "image": image_response(),
    "i2p": sse("A small ", "orange square"),
    "improve": sse("A majestic dog ", "in a misty forest"),
}


class MockOpenRouter:
    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.responses: dict[str, dict] = {}
        self._lock = threading.Lock()
        mock = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # keep test output quiet
                pass

            def do_GET(self):
                mock._handle(self, None)

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                try:
                    body = json.loads(raw) if raw else None
                except ValueError:
                    body = raw.decode(errors="replace")
                mock._handle(self, body)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}/api/v1"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    # ── test API ──────────────────────────────────────────────────────────────

    def reset(self) -> None:
        with self._lock:
            self.requests.clear()
            self.responses.clear()

    def on(self, kind: str, spec: dict) -> None:
        """Set the response for a request kind. Spec keys: status, json, sse, delay."""
        self.responses[kind] = spec

    def calls(self, kind: str) -> list[dict]:
        with self._lock:
            return [r for r in self.requests if r["kind"] == kind]

    def last(self, kind: str) -> dict:
        calls = self.calls(kind)
        assert calls, f"no {kind!r} request reached the mock upstream"
        return calls[-1]

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    # ── internals ─────────────────────────────────────────────────────────────

    @staticmethod
    def _classify(path: str, body) -> str:
        if path.endswith("/models"):
            return "models"
        if isinstance(body, dict):
            if body.get("modalities") == ["image"]:
                return "image"
            msgs = body.get("messages") or []
            system = msgs[0].get("content", "") if msgs and msgs[0].get("role") == "system" else ""
            if isinstance(system, str):
                if "analysing images" in system:
                    return "i2p"
                if "prompt engineer for AI image generation" in system:
                    return "improve"
        return "chat"

    def _handle(self, h: BaseHTTPRequestHandler, body) -> None:
        kind = self._classify(h.path, body)
        with self._lock:
            self.requests.append({
                "kind": kind, "method": h.command, "path": h.path,
                "headers": dict(h.headers), "body": body,
            })
        spec = self.responses.get(kind, DEFAULTS[kind])
        if spec.get("delay"):
            time.sleep(spec["delay"])
        try:
            if "sse" in spec:
                h.send_response(spec.get("status", 200))
                h.send_header("Content-Type", "text/event-stream")
                h.end_headers()
                for event in spec["sse"]:
                    data = event if isinstance(event, str) else json.dumps(event)
                    h.wfile.write(f"data: {data}\n\n".encode())
                    h.wfile.flush()
                    if spec.get("chunk_delay"):
                        time.sleep(spec["chunk_delay"])
            else:
                payload = json.dumps(spec.get("json", {})).encode()
                h.send_response(spec.get("status", 200))
                h.send_header("Content-Type", "application/json")
                h.send_header("Content-Length", str(len(payload)))
                h.end_headers()
                h.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass
