"""Vercel uchun yagona kirish nuqtasi (WSGI).

  POST /api/webhook  — Telegram har bir yangi xabarni shu yerga yuboradi
  GET  /api/cron     — Vercel Cron har kuni chaqiradi (hisobot + qarzdorlarga eslatma)
  GET  /             — holatni tekshirish
"""
import asyncio
import hmac
import json
import logging

import bot
import db

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("app")
_loop = None


def _run(coro):
    """Bitta doimiy event loop: issiq (warm) chaqiruvlarda ham aiogram to'g'ri ishlashi uchun."""
    global _loop
    if _loop is None or _loop.is_closed():
        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)
    return _loop.run_until_complete(coro)


def _reply(start_response, code: int, text: str):
    status = {200: "200 OK", 403: "403 Forbidden", 404: "404 Not Found",
              500: "500 Internal Server Error"}[code]
    body = text.encode()
    start_response(status, [("Content-Type", "text/plain; charset=utf-8"),
                            ("Content-Length", str(len(body)))])
    return [body]


def app(environ, start_response):
    path = environ.get("PATH_INFO", "/").rstrip("/") or "/"
    method = environ.get("REQUEST_METHOD", "GET")

    if path == "/api/webhook" and method == "POST":
        got = environ.get("HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN", "")
        if not bot.TOKEN or not hmac.compare_digest(got, bot.webhook_secret()):
            return _reply(start_response, 403, "forbidden")
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
            payload = json.loads(environ["wsgi.input"].read(length) or b"{}")
            db.reset()
            _run(bot.process_update(payload))
        except Exception:
            # Telegram qayta-qayta yubormasligi uchun baribir 200 qaytaramiz
            log.exception("Update qayta ishlanmadi")
        return _reply(start_response, 200, "ok")

    if path == "/api/cron":
        try:
            db.reset()
            return _reply(start_response, 200, _run(bot.run_daily_once()))
        except Exception as e:
            log.exception("Kunlik ish xatosi")
            return _reply(start_response, 500, f"xato: {type(e).__name__}")

    if path in ("/", "/api/webhook"):
        ready = bool(bot.TOKEN) and db.PG
        return _reply(start_response, 200, "Do'kon boti ishlayapti" if ready else
                      "Sozlanmagan: BOT_TOKEN va DATABASE_URL kerak")
    return _reply(start_response, 404, "not found")
