"""Botni serverga (webhook) yoki kompyuterga qaytarish.

  python scripts/set_webhook.py https://SIZNING-LOYIHA.vercel.app   -> serverga ulaydi
  python scripts/set_webhook.py --info                              -> hozirgi holat
  python scripts/set_webhook.py --delete                            -> webhookni o'chiradi
Token .env faylidan o'qiladi va ekranga chiqarilmaydi.
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bot  # noqa: E402


async def main(arg: str):
    async with bot.new_bot() as b:
        if arg == "--delete":
            await b.delete_webhook(drop_pending_updates=False)
            print("Webhook o'chirildi. Endi botni kompyuterda ishga tushirish mumkin.")
        elif arg.startswith("https://"):
            url = arg.rstrip("/") + "/api/webhook"
            await b.set_webhook(url, secret_token=bot.webhook_secret(),
                                allowed_updates=["message", "callback_query"],
                                drop_pending_updates=False)
            print("Webhook o'rnatildi:", url)
        info = await b.get_webhook_info()
        me = await b.get_me()
        print(f"Bot: @{me.username}")
        print("Webhook:", info.url or "(yo'q — bot kompyuter rejimida)")
        print("Kutilayotgan xabarlar:", info.pending_update_count)
        if info.last_error_message:
            print("Oxirgi xato:", info.last_error_message)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "--info"))
