# Do'kon demo boti

Kichik do'kon uchun Telegram bot. Biznes egasiga telefonda 1–2 daqiqada ko'rsatib, "sizga ham shunday qilib beraman" deyish uchun.

## Nima qila oladi

**Mijoz uchun**
- 🛍 Katalog: bo'limlar → mahsulot → ➕/➖ bilan savatga qo'shish
- 🛒 Savat va buyurtma: telefon (bitta tugma bilan), yetkazib berish yoki olib ketish, manzil yoki lokatsiya
- 📦 Buyurtma holati: do'kon egasi holatni o'zgartirsa, mijozga avtomatik xabar boradi
- ❓ Erkin savollarga avtomatik javob: "narxi qancha", "qayerdasiz", "soat nechigacha ochiq", "dostavka bormi"

**Do'kon egasi uchun (⚙️ Admin panel)**
- 🔔 Yangi buyurtma darhol telefonga keladi, holatini bitta tugma bilan o'zgartiradi
- 📊 Bugungi hisobot: buyurtmalar soni, tushum, eng ko'p sotilgan mahsulot, nasiya
- 💳 Nasiya daftari: qarzni yozish, "To'landi" tugmasi, qarzdorga bitta tugma bilan eslatma yuborish
- ⏰ Har kuni kechqurun hisobot avtomatik keladi. Muddati o'tgan qarzdorlarga eslatma 3 kunda bir marta o'zi yuboriladi
- 📥 Barcha buyurtma va nasiyani Excel faylda yuklab olish
- 🧪 Demo ma'lumot: ko'rsatishdan oldin hisobot bo'sh turmasligi uchun 6 ta namuna buyurtma va 2 ta nasiya qo'shadi

## Ishga tushirish (kompyuterda, 10 daqiqa)

1. **Bot yarating.** Telegramda @BotFather → `/newbot` → nom bering. U bergan tokenni nusxalang.
2. **ID raqamingizni bilib oling.** @userinfobot ga yozing, u `Id` raqamini beradi.
3. **Sozlang.** `.env.example` faylidan nusxa olib, nomini `.env` qiling. `BOT_TOKEN` va `ADMIN_IDS` ni to'ldiring. Xohlasangiz do'kon nomi va manzilini ham o'zgartiring.
4. **O'rnating va ishga tushiring** (Python 3.10 yoki yangisi kerak):
   ```
   pip install -r requirements.txt
   python bot.py
   ```
5. Telegramda botingizga `/start` yozing.

Mahsulotlarni o'zgartirish uchun `products.json` faylini tahrirlang, keyin `dokon.db` faylini o'chirib, botni qayta ishga tushiring.

Token maxfiy. Uni hech kimga bermang va `.env` faylini hech qayerga joylamang.

## Serverda doimiy ishlatish (Vercel + Neon, bepul)

Serverda bot xabarlarni o'zi so'ramaydi: Telegram har bir xabarni `/api/webhook` manziliga (`app.py`) yuboradi. Ma'lumotlar Neon Postgres bazasida saqlanadi. Kunlik hisobot Vercel Cron orqali har kuni 21:00–22:00 orasida keladi.

1. Vercel'da GitHub repodan loyiha yarating.
2. Loyiha → **Storage** → **Neon** (Postgres) ulang. `DATABASE_URL` o'zi qo'shiladi.
3. Loyiha → **Settings → Environment Variables** ga `BOT_TOKEN` qo'shing. `ADMIN_IDS` va kerak bo'lsa do'kon ma'lumotlarini ham shu yerga qo'shing, keyin **Redeploy** qiling.
4. Kompyuterda bir marta: `python scripts/set_webhook.py https://LOYIHA.vercel.app`

Botni kompyuterga qaytarish uchun: `python scripts/set_webhook.py --delete`, keyin `python bot.py`. Webhook o'rnatilgan paytda `bot.py` ishga tushmaydi. Bu atayin qilingan: kompyuterdagi bot serverdagisini tasodifan o'chirib qo'ymasligi kerak.

## Biznes egasiga qanday ko'rsatish (1 daqiqalik demo)

1. Ko'rsatishdan oldin admin panelda **🧪 Demo ma'lumot** tugmasini bosing.
2. Uning telefonida botni oching, katalogdan 2 ta mahsulot tanlab buyurtma bering.
3. Shu soniyada sizning telefoningizga **🔔 Yangi buyurtma** keladi. Uni ko'rsating va **🚚 Yo'lda** tugmasini bosing. Uning telefoniga holat haqida xabar keladi.
4. **📊 Bugungi hisobot** va **💳 Nasiya daftari → 🔔 Eslatma yuborish** ni ko'rsating.
5. Savol bering: "Hozir buyurtma va nasiyani qanday yuritasiz?" Keyin jim turing, gapni u boshlasin.
