"""Do'kon boti uchun ma'lumotlar bazasi.

DATABASE_URL berilgan bo'lsa Postgres (masalan Neon, Vercel'da) ishlatiladi,
aks holda kompyuterdagi SQLite fayli (dokon.db).
"""
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

DB_PATH = Path(__file__).with_name("dokon.db")
PRODUCTS_PATH = Path(__file__).with_name("products.json")
TZ = ZoneInfo(os.getenv("TIMEZONE", "Asia/Tashkent"))


def _database_url() -> str:
    for key in ("DATABASE_URL", "POSTGRES_URL", "NEON_DATABASE_URL"):
        if os.getenv(key):
            return os.environ[key]
    return ""


DATABASE_URL = _database_url()
PG = bool(DATABASE_URL)
_pg = None


class Row(dict):
    """Ustun nomi bilan ham, tartib raqami bilan ham o'qiladigan qator."""

    def __init__(self, names, values):
        super().__init__(zip(names, values))
        self._values = list(values)

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


def _pg_row_factory(cursor):
    names = [d.name for d in cursor.description] if cursor.description else []
    return lambda values: Row(names, values)


class _PgConn:
    """psycopg ulanishini sqlite uslubidagi `?` belgilari bilan ishlatadi."""

    def __init__(self, raw):
        self.raw = raw

    def execute(self, sql, params=()):
        return self.raw.execute(sql.replace("?", "%s"), params)


def reset() -> None:
    """Serverless muhitda har bir so'rov boshida yangi ulanish ochish uchun."""
    global _pg
    if _pg is not None:
        try:
            _pg.close()
        except Exception:
            pass
    _pg = None


@contextmanager
def conn():
    global _pg
    if PG:
        import psycopg

        if _pg is None or _pg.closed:
            _pg = psycopg.connect(DATABASE_URL, autocommit=True,
                                  row_factory=_pg_row_factory, prepare_threshold=None)
        with _pg.transaction():
            yield _PgConn(_pg)
    else:
        c = sqlite3.connect(DB_PATH)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        finally:
            c.close()


def now() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")


def today() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d")


def norm_phone(phone: str) -> str:
    """Telefonni solishtirish uchun oxirgi 9 raqamga keltiradi."""
    digits = re.sub(r"\D", "", phone or "")
    return digits[-9:]


def fmt_sum(n) -> str:
    return f"{int(n):,}".replace(",", " ") + " so'm"


_ID = "BIGSERIAL PRIMARY KEY" if PG else "INTEGER PRIMARY KEY AUTOINCREMENT"
SCHEMA = [
    "CREATE TABLE IF NOT EXISTS users(tg_id BIGINT PRIMARY KEY, name TEXT, phone TEXT, created TEXT)",
    f"CREATE TABLE IF NOT EXISTS products(id {_ID}, category TEXT, name TEXT, "
    "price BIGINT, unit TEXT, in_stock INTEGER DEFAULT 1)",
    "CREATE TABLE IF NOT EXISTS cart(tg_id BIGINT, product_id BIGINT, qty INTEGER, "
    "PRIMARY KEY(tg_id, product_id))",
    f"CREATE TABLE IF NOT EXISTS orders(id {_ID}, tg_id BIGINT, name TEXT, phone TEXT, "
    "delivery TEXT, address TEXT, total BIGINT, status TEXT, created TEXT)",
    "CREATE TABLE IF NOT EXISTS order_items(order_id BIGINT, product_id BIGINT, name TEXT, "
    "price BIGINT, qty INTEGER)",
    f"CREATE TABLE IF NOT EXISTS debts(id {_ID}, customer TEXT, phone TEXT, amount BIGINT, "
    "due TEXT, paid INTEGER DEFAULT 0, created TEXT, last_reminded TEXT)",
    "CREATE TABLE IF NOT EXISTS fsm(k TEXT PRIMARY KEY, state TEXT, data TEXT)",
    "CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)",
]
_initialized = False


def init_db() -> None:
    global _initialized
    if _initialized:
        return
    with conn() as c:
        for stmt in SCHEMA:
            c.execute(stmt)
        if c.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
            data = json.loads(PRODUCTS_PATH.read_text(encoding="utf-8"))
            for p in data:
                c.execute("INSERT INTO products(category,name,price,unit) VALUES(?,?,?,?)",
                          (p["category"], p["name"], p["price"], p["unit"]))
    _initialized = True


# ---------- Foydalanuvchilar ----------
def save_user(tg_id: int, name: str, phone: str | None = None) -> None:
    with conn() as c:
        row = c.execute("SELECT phone FROM users WHERE tg_id=?", (tg_id,)).fetchone()
        if row is None:
            c.execute("INSERT INTO users VALUES(?,?,?,?)", (tg_id, name, phone, now()))
        elif phone:
            c.execute("UPDATE users SET phone=?, name=? WHERE tg_id=?", (phone, name, tg_id))


def get_user(tg_id: int):
    with conn() as c:
        return c.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,)).fetchone()


def find_user_by_phone(phone: str):
    key = norm_phone(phone)
    if not key:
        return None
    with conn() as c:
        for u in c.execute("SELECT * FROM users WHERE phone IS NOT NULL").fetchall():
            if norm_phone(u["phone"]) == key:
                return u
    return None


# ---------- Katalog va savat ----------
def categories() -> list[str]:
    with conn() as c:
        return [r[0] for r in c.execute(
            "SELECT DISTINCT category FROM products WHERE in_stock=1 ORDER BY category").fetchall()]


def products_in(category: str):
    with conn() as c:
        return c.execute(
            "SELECT * FROM products WHERE category=? AND in_stock=1 ORDER BY name",
            (category,)).fetchall()


def product(pid: int):
    with conn() as c:
        return c.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()


def add_to_cart(tg_id: int, pid: int, qty: int = 1) -> int:
    with conn() as c:
        c.execute(
            "INSERT INTO cart(tg_id,product_id,qty) VALUES(?,?,?) "
            "ON CONFLICT(tg_id,product_id) DO UPDATE SET qty=cart.qty+excluded.qty",
            (tg_id, pid, qty))
        c.execute("DELETE FROM cart WHERE qty<=0")
        row = c.execute("SELECT qty FROM cart WHERE tg_id=? AND product_id=?",
                        (tg_id, pid)).fetchone()
        return row["qty"] if row else 0


def cart_items(tg_id: int):
    with conn() as c:
        return c.execute(
            "SELECT p.id, p.name, p.price, p.unit, ct.qty, p.price*ct.qty AS sum "
            "FROM cart ct JOIN products p ON p.id=ct.product_id WHERE ct.tg_id=? ORDER BY p.name",
            (tg_id,)).fetchall()


def clear_cart(tg_id: int) -> None:
    with conn() as c:
        c.execute("DELETE FROM cart WHERE tg_id=?", (tg_id,))


# ---------- Buyurtmalar ----------
STATUSES = {
    "new": "🆕 Yangi",
    "accepted": "✅ Qabul qilindi",
    "onway": "🚚 Yo'lda",
    "done": "✔️ Yetkazildi",
    "cancel": "❌ Bekor qilindi",
}


def create_order(tg_id: int, name: str, phone: str, delivery: str, address: str) -> int | None:
    items = cart_items(tg_id)
    if not items:
        return None
    total = sum(int(i["sum"]) for i in items)
    with conn() as c:
        oid = c.execute(
            "INSERT INTO orders(tg_id,name,phone,delivery,address,total,status,created) "
            "VALUES(?,?,?,?,?,?,?,?) RETURNING id",
            (tg_id, name, phone, delivery, address, total, "new", now())).fetchone()[0]
        for i in items:
            c.execute("INSERT INTO order_items VALUES(?,?,?,?,?)",
                      (oid, i["id"], i["name"], i["price"], i["qty"]))
        c.execute("DELETE FROM cart WHERE tg_id=?", (tg_id,))
    return oid


def order(oid: int):
    with conn() as c:
        return c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()


def order_lines(oid: int):
    with conn() as c:
        return c.execute("SELECT * FROM order_items WHERE order_id=?", (oid,)).fetchall()


def set_status(oid: int, status: str) -> None:
    with conn() as c:
        c.execute("UPDATE orders SET status=? WHERE id=?", (status, oid))


def user_orders(tg_id: int, limit: int = 5):
    with conn() as c:
        return c.execute("SELECT * FROM orders WHERE tg_id=? ORDER BY id DESC LIMIT ?",
                         (tg_id, limit)).fetchall()


def open_orders():
    with conn() as c:
        return c.execute(
            "SELECT * FROM orders WHERE status IN ('new','accepted','onway') ORDER BY id"
        ).fetchall()


# ---------- Nasiya daftari ----------
def add_debt(customer: str, phone: str, amount: int, days: int) -> int:
    due = (datetime.now(TZ) + timedelta(days=days)).strftime("%Y-%m-%d")
    with conn() as c:
        return c.execute(
            "INSERT INTO debts(customer,phone,amount,due,created) VALUES(?,?,?,?,?) RETURNING id",
            (customer, phone, amount, due, now())).fetchone()[0]


def open_debts():
    with conn() as c:
        return c.execute("SELECT * FROM debts WHERE paid=0 ORDER BY due").fetchall()


def debt(did: int):
    with conn() as c:
        return c.execute("SELECT * FROM debts WHERE id=?", (did,)).fetchone()


def mark_paid(did: int) -> None:
    with conn() as c:
        c.execute("UPDATE debts SET paid=1 WHERE id=?", (did,))


def mark_reminded(did: int) -> None:
    with conn() as c:
        c.execute("UPDATE debts SET last_reminded=? WHERE id=?", (now(), did))


def debts_to_remind(every_days: int = 3):
    """Muddati o'tgan va oxirgi eslatmadan beri `every_days` kun o'tgan qarzlar."""
    limit = (datetime.now(TZ) - timedelta(days=every_days)).strftime("%Y-%m-%d %H:%M:%S")
    with conn() as c:
        return c.execute(
            "SELECT * FROM debts WHERE paid=0 AND due<=? "
            "AND (last_reminded IS NULL OR last_reminded<=?)", (today(), limit)).fetchall()


# ---------- Hisobot ----------
def day_report(day: str | None = None) -> dict:
    day = day or today()
    with conn() as c:
        o = c.execute(
            "SELECT COUNT(*) AS n, COALESCE(SUM(total),0) AS s FROM orders "
            "WHERE created LIKE ? AND status!='cancel'", (day + "%",)).fetchone()
        top = c.execute(
            "SELECT oi.name AS name, SUM(oi.qty) AS q FROM order_items oi JOIN orders o "
            "ON o.id=oi.order_id WHERE o.created LIKE ? AND o.status!='cancel' "
            "GROUP BY oi.name ORDER BY q DESC LIMIT 3", (day + "%",)).fetchall()
        d = c.execute("SELECT COUNT(*) AS n, COALESCE(SUM(amount),0) AS s FROM debts "
                      "WHERE paid=0").fetchone()
        overdue = c.execute("SELECT COUNT(*) FROM debts WHERE paid=0 AND due<?",
                            (day,)).fetchone()[0]
        new_users = c.execute("SELECT COUNT(*) FROM users WHERE created LIKE ?",
                              (day + "%",)).fetchone()[0]
    return {
        "day": day, "orders": int(o["n"]), "revenue": int(o["s"]),
        "top": [(r["name"], int(r["q"])) for r in top],
        "debt_count": int(d["n"]), "debt_sum": int(d["s"]), "overdue": int(overdue),
        "new_users": int(new_users),
    }


def export_rows():
    with conn() as c:
        orders_ = c.execute("SELECT * FROM orders ORDER BY id").fetchall()
        debts_ = c.execute("SELECT * FROM debts ORDER BY id").fetchall()
    return orders_, debts_


# ---------- Bot holati (FSM) va xizmat ma'lumotlari ----------
def fsm_get(k: str):
    with conn() as c:
        return c.execute("SELECT state, data FROM fsm WHERE k=?", (k,)).fetchone()


def fsm_set_state(k: str, state: str | None) -> None:
    with conn() as c:
        c.execute("INSERT INTO fsm(k,state,data) VALUES(?,?,?) "
                  "ON CONFLICT(k) DO UPDATE SET state=excluded.state", (k, state, "{}"))


def fsm_set_data(k: str, data: dict) -> None:
    with conn() as c:
        c.execute("INSERT INTO fsm(k,state,data) VALUES(?,?,?) "
                  "ON CONFLICT(k) DO UPDATE SET data=excluded.data",
                  (k, None, json.dumps(data, ensure_ascii=False)))


def claim_daily_run(day: str) -> bool:
    """Kunlik ish shu kun uchun hali bajarilmagan bo'lsa True qaytarib, belgilab qo'yadi."""
    with conn() as c:
        row = c.execute("SELECT v FROM meta WHERE k='daily_run'").fetchone()
        if row and row[0] == day:
            return False
        c.execute("INSERT INTO meta(k,v) VALUES('daily_run',?) "
                  "ON CONFLICT(k) DO UPDATE SET v=excluded.v", (day,))
        return True
