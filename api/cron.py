"""Vercel Cron har kuni chaqiradi: hisobot + qarzdorlarga eslatma. Kuniga bir marta ishlaydi."""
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


import logging
from http.server import BaseHTTPRequestHandler


import bot  # noqa: E402
import db  # noqa: E402

log = logging.getLogger("cron")


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            db.reset()
            result = run(bot.run_daily_once())
            code = 200
        except Exception as e:
            log.exception("Kunlik ish xatosi")
            result, code = f"xato: {type(e).__name__}", 500
        body = result.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
