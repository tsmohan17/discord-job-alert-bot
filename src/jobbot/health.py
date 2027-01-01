from __future__ import annotations

import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .bot import JobBot

STARTUP_GRACE_SECONDS = 300


class HealthServer:
    """Handle returned by start_health_server; exposes async cleanup()."""

    def __init__(self, server: ThreadingHTTPServer, thread: threading.Thread) -> None:
        self._server = server
        self._thread = thread

    async def cleanup(self) -> None:
        await asyncio.to_thread(self._server.shutdown)
        self._server.server_close()
        self._thread.join(timeout=2)


async def start_health_server(bot: "JobBot", port: int) -> HealthServer | None:
    """GET /health on a dedicated daemon thread so scraping can never stall probes.
    It never queries the database."""
    if port <= 0:
        return None
    started = time.monotonic()

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path not in ("/health", "/"):
                self.send_response(404)
                self.end_headers()
                return
            ready = bot.is_ready()
            uptime = int(time.monotonic() - started)
            healthy = ready or (time.monotonic() - started) < STARTUP_GRACE_SECONDS
            payload = json.dumps(
                {
                    "status": "ok" if healthy else "unhealthy",
                    "discord_ready": ready,
                    "uptime_seconds": uptime,
                    "db_statements_this_session": bot.store.ops,
                }
            ).encode("utf-8")
            self.send_response(200 if healthy else 503)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

    server = ThreadingHTTPServer(("0.0.0.0", port), _Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, name="health-server", daemon=True)
    thread.start()
    return HealthServer(server, thread)
