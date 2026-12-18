"""Do'kon uchun demo Telegram bot.

Mijoz uchun: katalog, savat, buyurtma, buyurtma holati, tez-tez so'raladigan savollar.
Do'kon egasi uchun: yangi buyurtma xabari, holatni o'zgartirish, nasiya daftari,
qarzdorga eslatma, kunlik hisobot (har kuni 21:00 da) va Excel eksport.
"""
import asyncio
import io
import logging
import os
from datetime import datetime, timedelta
from html import escape as _escape
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (BufferedInputFile, CallbackQuery, KeyboardButton,
                           Message, ReplyKeyboardMarkup, ReplyKeyboardRemove)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from dotenv import load_dotenv

import db


def escape(s) -> str:
    """HTML-ni xavfsiz qiladi (apostrofni o'zgartirmaydi)."""
    return _escape(str(s), quote=False)

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x}
SHOP_NAME = os.getenv("SHOP_NAME", "Baraka do'koni")
SHOP_ADDRESS = os.getenv("SHOP_ADDRESS", "Namangan sh., Mustaqillik ko'chasi 12")
SHOP_HOURS = os.getenv("SHOP_HOURS", "Har kuni 08:00 – 22:00")
SHOP_PHONE = os.getenv("SHOP_PHONE", "+998 90 000 00 00")
DELIVERY_INFO = os.getenv("DELIVERY_INFO", "Shahar ichida yetkazib berish — 10 000 so'm, "
                                           "200 000 so'mdan ortiq buyurtmaga bepul")
REPORT_HOUR = int(os.getenv("REPORT_HOUR", "21"))
TZ = ZoneInfo(os.getenv("TIMEZONE", "Asia/Tashkent"))

router = Router()
log = logging.getLogger("dokon")

# ---------- Tugmalar ----------
B_CATALOG, B_CART, B_ORDERS, B_INFO = "🛍 Katalog", "🛒 Savat", "📦 Buyurtmalarim", "ℹ️ Ma'lumot"
B_ADMIN = "⚙️ Admin panel"
B_REPORT, B_OPEN, B_DEBTS, B_ADD_DEBT = ("📊 Bugungi hisobot", "📋 Ochiq buyurtmalar",
                                        "💳 Nasiya daftari", "➕ Nasiya yozish")
B_EXPORT, B_DEMO, B_BACK = "📥 Excelga yuklash", "🧪 Demo ma'lumot", "⬅️ Orqaga"


def is_admin(uid: int) -> bool:
    return uid in ADMIN_IDS


def main_kb(uid: int) -> ReplyKeyboardMarkup:
    rows = [[KeyboardButton(text=B_CATALOG), KeyboardButton(text=B_CART)],
            [KeyboardButton(text=B_ORDERS), KeyboardButton(text=B_INFO)]]
    if is_admin(uid):
        rows.append([KeyboardButton(text=B_ADMIN)])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def admin_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text=B_REPORT), KeyboardButton(text=B_OPEN)],
        [KeyboardButton(text=B_DEBTS), KeyboardButton(text=B_ADD_DEBT)],
        [KeyboardButton(text=B_EXPORT), KeyboardButton(text=B_DEMO)],
        [KeyboardButton(text=B_BACK)]], resize_keyboard=True)


def contact_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="📱 Raqamni yuborish", request_contact=True)],
        [KeyboardButton(text="❌ Bekor qilish")]], resize_keyboard=True, one_time_keyboard=True)


def delivery_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="🚚 Yetkazib berish"), KeyboardButton(text="🏪 O'zim olib ketaman")],
        [KeyboardButton(text="❌ Bekor qilish")]], resize_keyboard=True, one_time_keyboard=True)


def location_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="📍 Lokatsiyani yuborish", request_location=True)],
        [KeyboardButton(text="❌ Bekor qilish")]], resize_keyboard=True, one_time_keyboard=True)


class Checkout(StatesGroup):
    phone = State()
    delivery = State()
    address = State()
    confirm = State()


class DebtForm(StatesGroup):
    name = State()
    phone = State()
    amount = State()
    days = State()


# ---------- Start ----------
@router.message(CommandStart())
async def start(m: Message, state: FSMContext):
    await state.clear()
    db.save_user(m.from_user.id, m.from_user.full_name)
    await m.answer(
        f"Assalomu alaykum, <b>{escape(m.from_user.first_name)}</b>! 👋\n"
        f"<b>{escape(SHOP_NAME)}</b> botiga xush kelibsiz.\n\n"
        "Bu yerda mahsulotlarni ko'rib, buyurtma berishingiz mumkin — "
        "24/7, navbatsiz va qo'ng'iroqsiz.",
        reply_markup=main_kb(m.from_user.id))


@router.message(F.text == "❌ Bekor qilish")
async def cancel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Bekor qilindi.", reply_markup=main_kb(m.from_user.id))


# ---------- Katalog ----------
def categories_markup():
    kb = InlineKeyboardBuilder()
    for i, cat in enumerate(db.categories()):
        kb.button(text=cat, callback_data=f"cat:{i}")
    kb.adjust(2)
    return kb.as_markup()


@router.message(F.text == B_CATALOG)
async def catalog(m: Message):
    await m.answer("Bo'limni tanlang:", reply_markup=categories_markup())


@router.callback_query(F.data == "cats")
async def back_to_cats(c: CallbackQuery):
    await c.message.edit_text("Bo'limni tanlang:", reply_markup=categories_markup())
    await c.answer()


@router.callback_query(F.data.startswith("cat:"))
async def show_category(c: CallbackQuery):
    cats = db.categories()
    idx = int(c.data.split(":")[1])
    if idx >= len(cats):
        return await c.answer("Bo'lim topilmadi")
    kb = InlineKeyboardBuilder()
    for p in db.products_in(cats[idx]):
        kb.button(text=f"{p['name']} — {db.fmt_sum(p['price'])}", callback_data=f"p:{p['id']}:{idx}")
    kb.button(text="⬅️ Bo'limlar", callback_data="cats")
    kb.adjust(1)
    await c.message.edit_text(f"<b>{escape(cats[idx])}</b>", reply_markup=kb.as_markup())
    await c.answer()


def product_markup(pid: int, cat_idx: int, in_cart: int):
    kb = InlineKeyboardBuilder()
    kb.button(text="➖", callback_data=f"add:{pid}:-1:{cat_idx}")
    kb.button(text=f"Savatda: {in_cart}", callback_data="noop")
    kb.button(text="➕", callback_data=f"add:{pid}:1:{cat_idx}")
    kb.button(text="🛒 Savatga o'tish", callback_data="cart")
    kb.button(text="⬅️ Ortga", callback_data=f"cat:{cat_idx}")
    kb.adjust(3, 2)
    return kb.as_markup()


def product_text(p) -> str:
    return (f"<b>{escape(p['name'])}</b>\n"
            f"Narxi: <b>{db.fmt_sum(p['price'])}</b> / {escape(p['unit'])}")


def qty_in_cart(uid: int, pid: int) -> int:
    return next((i["qty"] for i in db.cart_items(uid) if i["id"] == pid), 0)


@router.callback_query(F.data.startswith("p:"))
async def show_product(c: CallbackQuery):
    _, pid, idx = c.data.split(":")
    p = db.product(int(pid))
    await c.message.edit_text(product_text(p), reply_markup=product_markup(
        p["id"], int(idx), qty_in_cart(c.from_user.id, p["id"])))
    await c.answer()


@router.callback_query(F.data.startswith("add:"))
async def add(c: CallbackQuery):
    _, pid, delta, idx = c.data.split(":")
    if int(delta) < 0 and qty_in_cart(c.from_user.id, int(pid)) == 0:
        return await c.answer("Savat bo'sh")
    q = db.add_to_cart(c.from_user.id, int(pid), int(delta))
    p = db.product(int(pid))
    await c.message.edit_reply_markup(reply_markup=product_markup(p["id"], int(idx), q))
    await c.answer("Qo'shildi ✅" if int(delta) > 0 else "Olib tashlandi")


@router.callback_query(F.data == "noop")
async def noop(c: CallbackQuery):
    await c.answer()


# ---------- Savat ----------
def cart_view(uid: int):
    items = db.cart_items(uid)
    if not items:
        return "🛒 Savatingiz bo'sh. Katalogdan mahsulot tanlang.", None
    lines = [f"• {escape(i['name'])} × {i['qty']} = {db.fmt_sum(i['sum'])}" for i in items]
    total = sum(i["sum"] for i in items)
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Buyurtma berish", callback_data="checkout")
    kb.button(text="🗑 Tozalash", callback_data="clear")
    kb.button(text="🛍 Xaridni davom ettirish", callback_data="cats")
    kb.adjust(2, 1)
    return ("<b>Savatingiz:</b>\n" + "\n".join(lines) +
            f"\n\n<b>Jami: {db.fmt_sum(total)}</b>"), kb.as_markup()


@router.message(F.text == B_CART)
async def cart(m: Message):
    text, kb = cart_view(m.from_user.id)
    await m.answer(text, reply_markup=kb)


@router.callback_query(F.data == "cart")
async def cart_cb(c: CallbackQuery):
    text, kb = cart_view(c.from_user.id)
    await c.message.edit_text(text, reply_markup=kb)
    await c.answer()


@router.callback_query(F.data == "clear")
async def clear(c: CallbackQuery):
    db.clear_cart(c.from_user.id)
    await c.message.edit_text("🗑 Savat tozalandi.")
    await c.answer()


# ---------- Buyurtma berish ----------
@router.callback_query(F.data == "checkout")
async def checkout(c: CallbackQuery, state: FSMContext):
    if not db.cart_items(c.from_user.id):
        return await c.answer("Savat bo'sh")
    await c.answer()
    user = db.get_user(c.from_user.id)
    if user and user["phone"]:
        await state.update_data(phone=user["phone"])
        await state.set_state(Checkout.delivery)
        return await c.message.answer("Qanday olasiz?", reply_markup=delivery_kb())
    await state.set_state(Checkout.phone)
    await c.message.answer("Telefon raqamingizni yuboring 👇", reply_markup=contact_kb())


@router.message(Checkout.phone, F.contact)
async def got_phone(m: Message, state: FSMContext):
    phone = m.contact.phone_number
    db.save_user(m.from_user.id, m.from_user.full_name, phone)
    await state.update_data(phone=phone)
    await state.set_state(Checkout.delivery)
    await m.answer("Rahmat! Qanday olasiz?", reply_markup=delivery_kb())


@router.message(Checkout.phone)
async def phone_text(m: Message, state: FSMContext):
    if len(db.norm_phone(m.text or "")) < 9:
        return await m.answer("Iltimos, pastdagi tugma orqali raqamni yuboring.")
    db.save_user(m.from_user.id, m.from_user.full_name, m.text)
    await state.update_data(phone=m.text)
    await state.set_state(Checkout.delivery)
    await m.answer("Qanday olasiz?", reply_markup=delivery_kb())


@router.message(Checkout.delivery, F.text.in_({"🚚 Yetkazib berish", "🏪 O'zim olib ketaman"}))
async def got_delivery(m: Message, state: FSMContext):
    if m.text.startswith("🏪"):
        await state.update_data(delivery="Olib ketish", address=SHOP_ADDRESS)
        return await ask_confirm(m, state)
    await state.update_data(delivery="Yetkazib berish")
    await state.set_state(Checkout.address)
    await m.answer("Manzilni yozing yoki lokatsiya yuboring:", reply_markup=location_kb())


@router.message(Checkout.address, F.location)
async def got_location(m: Message, state: FSMContext):
    loc = m.location
    await state.update_data(address=f"https://maps.google.com/?q={loc.latitude},{loc.longitude}")
    await ask_confirm(m, state)


@router.message(Checkout.address, F.text)
async def got_address(m: Message, state: FSMContext):
    await state.update_data(address=m.text)
    await ask_confirm(m, state)


async def ask_confirm(m: Message, state: FSMContext):
    data = await state.get_data()
    text, _ = cart_view(m.from_user.id)
    await state.set_state(Checkout.confirm)
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Tasdiqlash", callback_data="confirm")
    kb.button(text="❌ Bekor", callback_data="abort")
    await m.answer("Tekshirib oling 👇", reply_markup=ReplyKeyboardRemove())
    await m.answer(f"{text}\n\n📞 {escape(data['phone'])}\n🚚 {data['delivery']}\n"
                   f"📍 {escape(data['address'])}", reply_markup=kb.as_markup())


@router.callback_query(Checkout.confirm, F.data == "abort")
async def abort(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await c.message.edit_text("Buyurtma bekor qilindi. Savat saqlanib qoldi.")
    await c.message.answer("Asosiy menyu", reply_markup=main_kb(c.from_user.id))
    await c.answer()


@router.callback_query(Checkout.confirm, F.data == "confirm")
async def confirm(c: CallbackQuery, state: FSMContext, bot: Bot):
    data = await state.get_data()
    await state.clear()
    oid = db.create_order(c.from_user.id, c.from_user.full_name, data["phone"],
                          data["delivery"], data["address"])
    if not oid:
        return await c.answer("Savat bo'sh")
    await c.message.edit_text(
        f"🎉 Buyurtma <b>#{oid}</b> qabul qilindi!\n"
        "Holati o'zgarganda shu yerga xabar keladi.")
    await c.message.answer("Asosiy menyu", reply_markup=main_kb(c.from_user.id))
    await c.answer()
    await notify_admins_new_order(bot, oid)


def order_text(oid: int) -> str:
    o = db.order(oid)
    lines = [f"• {escape(i['name'])} × {i['qty']} = {db.fmt_sum(i['price'] * i['qty'])}"
             for i in db.order_lines(oid)]
    return (f"<b>Buyurtma #{oid}</b> — {db.STATUSES[o['status']]}\n"
            f"👤 {escape(o['name'])}\n📞 {escape(o['phone'])}\n"
            f"🚚 {o['delivery']}\n📍 {escape(o['address'])}\n🕒 {o['created']}\n\n"
            + "\n".join(lines) + f"\n\n<b>Jami: {db.fmt_sum(o['total'])}</b>")


def order_admin_kb(oid: int):
    kb = InlineKeyboardBuilder()
    for code in ("accepted", "onway", "done", "cancel"):
        kb.button(text=db.STATUSES[code], callback_data=f"st:{oid}:{code}")
    kb.adjust(2)
    return kb.as_markup()


async def notify_admins_new_order(bot: Bot, oid: int):
    for aid in ADMIN_IDS:
        try:
            await bot.send_message(aid, "🔔 <b>Yangi buyurtma!</b>\n\n" + order_text(oid),
                                   reply_markup=order_admin_kb(oid))
        except Exception as e:  # admin botni bloklagan bo'lishi mumkin
            log.warning("Adminga yuborilmadi %s: %s", aid, e)


@router.callback_query(F.data.startswith("st:"))
async def change_status(c: CallbackQuery, bot: Bot):
    if not is_admin(c.from_user.id):
        return await c.answer("Ruxsat yo'q")
    _, oid, code = c.data.split(":")
    oid = int(oid)
    db.set_status(oid, code)
    await c.message.edit_text(order_text(oid), reply_markup=order_admin_kb(oid))
    await c.answer("Holat yangilandi")
    o = db.order(oid)
    try:
        await bot.send_message(o["tg_id"], f"📦 Buyurtma <b>#{oid}</b>: {db.STATUSES[code]}")
    except Exception as e:
        log.warning("Mijozga yuborilmadi: %s", e)


@router.message(F.text == B_ORDERS)
async def my_orders(m: Message):
    orders = db.user_orders(m.from_user.id)
    if not orders:
        return await m.answer("Hali buyurtma bermagansiz.")
    lines = [f"#{o['id']} — {db.fmt_sum(o['total'])} — {db.STATUSES[o['status']]}\n"
             f"   <i>{o['created'][:16]}</i>" for o in orders]
    await m.answer("<b>Oxirgi buyurtmalaringiz:</b>\n\n" + "\n".join(lines))


# ---------- Ma'lumot ----------
INFO_TEXT = (f"🏪 <b>{escape(SHOP_NAME)}</b>\n\n📍 {escape(SHOP_ADDRESS)}\n"
             f"🕒 {escape(SHOP_HOURS)}\n📞 {escape(SHOP_PHONE)}\n🚚 {escape(DELIVERY_INFO)}")


@router.message(F.text == B_INFO)
async def info(m: Message):
    await m.answer(INFO_TEXT)


# ---------- Admin panel ----------
@router.message(F.text == B_ADMIN)
async def admin_panel(m: Message):
    if not is_admin(m.from_user.id):
        return
    await m.answer("⚙️ Admin panel", reply_markup=admin_kb())


@router.message(F.text == B_BACK)
async def back(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Asosiy menyu", reply_markup=main_kb(m.from_user.id))


def report_text(r: dict) -> str:
    top = "\n".join(f"   {i}. {escape(n)} — {q} ta" for i, (n, q) in enumerate(r["top"], 1)) \
        or "   —"
    return (f"📊 <b>Hisobot: {r['day']}</b>\n\n"
            f"🧾 Buyurtmalar: <b>{r['orders']}</b>\n"
            f"💰 Tushum: <b>{db.fmt_sum(r['revenue'])}</b>\n"
            f"👥 Yangi mijozlar: <b>{r['new_users']}</b>\n\n"
            f"🔥 Eng ko'p sotilgan:\n{top}\n\n"
            f"💳 Nasiya: <b>{r['debt_count']} ta, {db.fmt_sum(r['debt_sum'])}</b>\n"
            f"⏰ Muddati o'tgan: <b>{r['overdue']} ta</b>")


@router.message(F.text == B_REPORT)
async def report(m: Message):
    if is_admin(m.from_user.id):
        await m.answer(report_text(db.day_report()))


@router.message(F.text == B_OPEN)
async def open_orders(m: Message):
    if not is_admin(m.from_user.id):
        return
    orders = db.open_orders()
    if not orders:
        return await m.answer("Ochiq buyurtma yo'q ✅")
    for o in orders[:10]:
        await m.answer(order_text(o["id"]), reply_markup=order_admin_kb(o["id"]))


# ---------- Nasiya daftari ----------
def debt_line(d) -> str:
    overdue = d["due"] < datetime.now(TZ).strftime("%Y-%m-%d")
    return (f"{'⏰' if overdue else '🕒'} <b>{escape(d['customer'])}</b> — "
            f"{db.fmt_sum(d['amount'])}\n📞 {escape(d['phone'])} · muddat: {d['due']}")


@router.message(F.text == B_DEBTS)
async def debts(m: Message):
    if not is_admin(m.from_user.id):
        return
    items = db.open_debts()
    if not items:
        return await m.answer("💳 Nasiya daftari bo'sh.")
    total = sum(d["amount"] for d in items)
    await m.answer(f"💳 <b>Nasiya: {len(items)} ta, jami {db.fmt_sum(total)}</b>")
    for d in items[:15]:
        kb = InlineKeyboardBuilder()
        kb.button(text="🔔 Eslatma yuborish", callback_data=f"rem:{d['id']}")
        kb.button(text="💸 To'landi", callback_data=f"paid:{d['id']}")
        await m.answer(debt_line(d), reply_markup=kb.as_markup())


@router.message(F.text == B_ADD_DEBT)
async def add_debt_start(m: Message, state: FSMContext):
    if not is_admin(m.from_user.id):
        return
    await state.set_state(DebtForm.name)
    await m.answer("Mijozning ismi:", reply_markup=ReplyKeyboardRemove())


@router.message(DebtForm.name, F.text)
async def debt_name(m: Message, state: FSMContext):
    await state.update_data(name=m.text.strip())
    await state.set_state(DebtForm.phone)
    await m.answer("Telefon raqami (masalan 90 123 45 67):")


@router.message(DebtForm.phone, F.text)
async def debt_phone(m: Message, state: FSMContext):
    if len(db.norm_phone(m.text)) < 9:
        return await m.answer("Raqam to'liq emas, qaytadan yozing:")
    await state.update_data(phone=m.text.strip())
    await state.set_state(DebtForm.amount)
    await m.answer("Summa (so'mda, faqat raqam):")


@router.message(DebtForm.amount, F.text)
async def debt_amount(m: Message, state: FSMContext):
    digits = "".join(ch for ch in m.text if ch.isdigit())
    if not digits or int(digits) <= 0:
        return await m.answer("Faqat raqam yozing, masalan 150000:")
    await state.update_data(amount=int(digits))
    await state.set_state(DebtForm.days)
    kb = InlineKeyboardBuilder()
    for d in (3, 7, 14, 30):
        kb.button(text=f"{d} kun", callback_data=f"days:{d}")
    await m.answer("Necha kunda qaytaradi?", reply_markup=kb.as_markup())


@router.callback_query(DebtForm.days, F.data.startswith("days:"))
async def debt_days(c: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    await state.clear()
    did = db.add_debt(data["name"], data["phone"], data["amount"], int(c.data.split(":")[1]))
    d = db.debt(did)
    linked = "✅ mijoz botda bor — eslatma avtomatik boradi" if db.find_user_by_phone(d["phone"]) \
        else "ℹ️ mijoz hali botda yo'q — eslatmani qo'lda yuborasiz"
    await c.message.edit_text("💳 Yozib qo'yildi:\n\n" + debt_line(d) + f"\n\n{linked}")
    await c.message.answer("⚙️ Admin panel", reply_markup=admin_kb())
    await c.answer()


def reminder_text(d) -> str:
    return (f"Assalomu alaykum, {escape(d['customer'])}! 🙂\n"
            f"{escape(SHOP_NAME)}dan eslatma: sizda <b>{db.fmt_sum(d['amount'])}</b> "
            f"nasiya bor (muddat: {d['due']}).\n"
            f"Qulay vaqtda to'lab ketsangiz, xursand bo'lamiz. Savollar uchun: "
            f"{escape(SHOP_PHONE)}")


async def send_reminder(bot: Bot, d) -> bool:
    user = db.find_user_by_phone(d["phone"])
    if not user:
        return False
    try:
        await bot.send_message(user["tg_id"], reminder_text(d))
    except Exception as e:
        log.warning("Eslatma yuborilmadi: %s", e)
        return False
    db.mark_reminded(d["id"])
    return True


@router.callback_query(F.data.startswith("rem:"))
async def remind(c: CallbackQuery, bot: Bot):
    if not is_admin(c.from_user.id):
        return await c.answer("Ruxsat yo'q")
    d = db.debt(int(c.data.split(":")[1]))
    if await send_reminder(bot, d):
        return await c.answer("🔔 Eslatma yuborildi", show_alert=True)
    await c.answer()
    await c.message.answer(
        "Mijoz hali botdan foydalanmagan. Quyidagi matnni nusxalab SMS yoki "
        "Telegramda yuboring:\n\n" + reminder_text(d))


@router.callback_query(F.data.startswith("paid:"))
async def paid(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        return await c.answer("Ruxsat yo'q")
    did = int(c.data.split(":")[1])
    db.mark_paid(did)
    await c.message.edit_text("✅ To'landi — " + debt_line(db.debt(did)))
    await c.answer("Yopildi")


# ---------- Excel eksport ----------
@router.message(F.text == B_EXPORT)
async def export(m: Message):
    if not is_admin(m.from_user.id):
        return
    from openpyxl import Workbook
    from openpyxl.styles import Font

    orders, debts_ = db.export_rows()
    wb = Workbook()
    ws = wb.active
    ws.title = "Buyurtmalar"
    ws.append(["№", "Sana", "Mijoz", "Telefon", "Olish usuli", "Manzil", "Summa", "Holat"])
    for o in orders:
        ws.append([o["id"], o["created"], o["name"], o["phone"], o["delivery"],
                   o["address"], o["total"], db.STATUSES[o["status"]]])
    ws2 = wb.create_sheet("Nasiya")
    ws2.append(["№", "Mijoz", "Telefon", "Summa", "Muddat", "Holat", "Yozilgan"])
    for d in debts_:
        ws2.append([d["id"], d["customer"], d["phone"], d["amount"], d["due"],
                    "To'langan" if d["paid"] else "Ochiq", d["created"]])
    for sheet in (ws, ws2):
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for col in sheet.columns:
            width = max(len(str(c.value or "")) for c in col) + 2
            sheet.column_dimensions[col[0].column_letter].width = min(width, 45)
    buf = io.BytesIO()
    wb.save(buf)
    name = f"dokon_hisobot_{datetime.now(TZ):%Y-%m-%d}.xlsx"
    await m.answer_document(BufferedInputFile(buf.getvalue(), filename=name),
                            caption="📥 Barcha buyurtmalar va nasiya daftari")


# ---------- Demo ma'lumot (ko'rsatish uchun) ----------
@router.message(F.text == B_DEMO)
async def demo(m: Message):
    if not is_admin(m.from_user.id):
        return
    import random
    names = ["Dilshod", "Malika", "Jasur", "Gulnora", "Bekzod", "Sevara"]
    for _ in range(6):
        cat = random.choice(db.categories())
        for p in random.sample(list(db.products_in(cat)), 2):
            db.add_to_cart(0, p["id"], random.randint(1, 4))
        db.create_order(0, random.choice(names), "+998 90 111 22 33",
                        random.choice(["Yetkazib berish", "Olib ketish"]), "Namangan sh.")
    db.add_debt("Rustam aka", "+998 91 222 33 44", 180000, -2)
    db.add_debt("Nodira opa", "+998 93 555 66 77", 75000, 5)
    await m.answer("🧪 6 ta demo buyurtma va 2 ta nasiya qo'shildi. "
                   "Endi «📊 Bugungi hisobot» va «💳 Nasiya daftari»ni bosib ko'ring.")


# ---------- Tez-tez so'raladigan savollar (erkin matn) ----------
FAQ = [
    (("narx", "qancha", "necha pul", "нарх", "сколько", "цена"),
     "Barcha narxlar katalogda 👉 «🛍 Katalog» tugmasini bosing."),
    (("manzil", "qayerda", "adres", "где", "joylash"), f"📍 {escape(SHOP_ADDRESS)}"),
    (("ochiq", "soat", "ish vaqti", "yopiq", "qachon"), f"🕒 {escape(SHOP_HOURS)}"),
    (("yetkaz", "dostavka", "доставка", "olib kel"), f"🚚 {escape(DELIVERY_INFO)}"),
    (("telefon", "raqam", "aloqa", "qo'ng'iroq"), f"📞 {escape(SHOP_PHONE)}"),
    (("nasiya", "qarz", "долг"),
     "Nasiya bo'yicha do'kon bilan bog'laning: " + escape(SHOP_PHONE)),
]


@router.message(F.text)
async def faq(m: Message):
    text = m.text.lower()
    for keys, answer in FAQ:
        if any(k in text for k in keys):
            return await m.answer(answer)
    await m.answer("Savolingizni tushunmadim 🙂 Pastdagi tugmalardan foydalaning yoki "
                   f"qo'ng'iroq qiling: {escape(SHOP_PHONE)}",
                   reply_markup=main_kb(m.from_user.id))


# ---------- Har kungi avtomatik ish: hisobot + eslatmalar ----------
async def run_daily(bot: Bot, force: bool = False) -> str:
    """Muddati o'tgan qarzdorlarga eslatma yuboradi va adminlarga kunlik hisobot jo'natadi.

    Bir kunda faqat bir marta bajariladi (force=True bo'lmasa).
    """
    db.init_db()
    if not force and not db.claim_daily_run(db.today()):
        return "bugun allaqachon bajarilgan"
    sent = 0
    for d in db.debts_to_remind():
        sent += await send_reminder(bot, d)
    text = report_text(db.day_report()) + f"\n\n🔔 Bugun avtomatik eslatma: {sent} ta"
    for aid in ADMIN_IDS:
        try:
            await bot.send_message(aid, text)
        except Exception as e:
            log.warning("Hisobot yuborilmadi %s: %s", aid, e)
    return f"hisobot yuborildi, eslatmalar: {sent}"


async def daily_loop(bot: Bot):
    """Kompyuterda ishlaganda: har kuni REPORT_HOUR da run_daily ni chaqiradi."""
    while True:
        now = datetime.now(TZ)
        nxt = now.replace(hour=REPORT_HOUR, minute=0, second=0, microsecond=0)
        if nxt <= now:
            nxt += timedelta(days=1)
        await asyncio.sleep((nxt - now).total_seconds())
        try:
            await run_daily(bot)
        except Exception as e:
            log.exception("Kunlik ishda xato: %s", e)


# ---------- Webhook (Vercel) ----------
_dp: Dispatcher | None = None


def get_dispatcher() -> Dispatcher:
    global _dp
    if _dp is None:
        from storage import DBStorage
        _dp = Dispatcher(storage=DBStorage())
        _dp.include_router(router)
    return _dp


def webhook_secret() -> str:
    """Telegram yuborgan so'rov haqiqiy ekanini tekshirish uchun (tokendan hosil qilinadi)."""
    import hashlib
    return hashlib.sha256(("dokon-webhook:" + TOKEN).encode()).hexdigest()[:48]


def new_bot() -> Bot:
    return Bot(TOKEN, default=DefaultBotProperties(parse_mode="HTML"))


async def process_update(payload: dict) -> None:
    from aiogram.types import Update
    db.init_db()
    async with new_bot() as bot:
        await get_dispatcher().feed_update(bot, Update.model_validate(payload, context={"bot": bot}))


async def run_daily_once(force: bool = False) -> str:
    async with new_bot() as bot:
        return await run_daily(bot, force=force)


# ---------- Kompyuterda ishga tushirish (polling) ----------
async def main():
    logging.basicConfig(level=logging.INFO)
    if not TOKEN:
        raise SystemExit("BOT_TOKEN topilmadi. .env faylini to'ldiring (README'ga qarang).")
    if not ADMIN_IDS:
        log.warning("ADMIN_IDS bo'sh — admin panel hech kimga ko'rinmaydi.")
    db.init_db()
    bot = new_bot()
    info = await bot.get_webhook_info()
    if info.url and os.getenv("FORCE_POLLING") != "1":
        await bot.session.close()
        raise SystemExit(
            "Bot hozir serverda (webhook) ishlayapti: " + info.url + "\n"
            "Kompyuterda ishga tushirish serverdagi botni o'chirib qo'yadi. "
            "Baribir kerak bo'lsa: FORCE_POLLING=1 bilan ishga tushiring.")
    await bot.delete_webhook(drop_pending_updates=False)
    dp = get_dispatcher()
    asyncio.create_task(daily_loop(bot))
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
