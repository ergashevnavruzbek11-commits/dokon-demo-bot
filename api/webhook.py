"""Telegram har bir yangi xabarni shu manzilga yuboradi: /api/webhook"""
import asyncio
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

_loop = None


def run(coro):
    """Bitta doimiy event loop: issiq (warm) chaqiruvlarda ham aiogram to'g'ri ishlashi uchun."""
    global _loop
    if _loop is None or _loop.is_closed():
        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)
    return _loop.run_until_complete(coro)


import hmac
import json
import logging
from http.server import BaseHTTPRequestHandler


import bot  # noqa: E402
import db  # noqa: E402

log = logging.getLogger("webhook")


class handler(BaseHTTPRequestHandler):
    def _send(self, code: int, text: str):
        body = text.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        ready = bool(bot.TOKEN) and db.PG
        self._send(200, "Do'kon boti ishlayapti" if ready else
                   "Sozlanmagan: BOT_TOKEN va DATABASE_URL kerak")

    def do_POST(self):
        got = self.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not bot.TOKEN or not hmac.compare_digest(got, bot.webhook_secret()):
            return self._send(403, "forbidden")
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
            db.reset()
            run(bot.process_update(payload))
        except Exception:
            # Telegram qayta-qayta yubormasligi uchun baribir 200 qaytaramiz
            log.exception("Update qayta ishlanmadi")
        self._send(200, "ok")
