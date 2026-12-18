"""Do'kon boti uchun SQLite ma'lumotlar bazasi."""
import json
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path(__file__).with_name("dokon.db")
PRODUCTS_PATH = Path(__file__).with_name("products.json")


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def norm_phone(phone: str) -> str:
    """Telefonni solishtirish uchun oxirgi 9 raqamga keltiradi."""
    digits = re.sub(r"\D", "", phone or "")
    return digits[-9:]


def fmt_sum(n: int | float) -> str:
    return f"{int(n):,}".replace(",", " ") + " so'm"


def conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init_db() -> None:
    with conn() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS users(
                tg_id INTEGER PRIMARY KEY, name TEXT, phone TEXT, created TEXT);
            CREATE TABLE IF NOT EXISTS products(
                id INTEGER PRIMARY KEY, category TEXT, name TEXT,
                price INTEGER, unit TEXT, in_stock INTEGER DEFAULT 1);
            CREATE TABLE IF NOT EXISTS cart(
                tg_id INTEGER, product_id INTEGER, qty INTEGER,
                PRIMARY KEY(tg_id, product_id));
            CREATE TABLE IF NOT EXISTS orders(
                id INTEGER PRIMARY KEY AUTOINCREMENT, tg_id INTEGER, name TEXT,
                phone TEXT, delivery TEXT, address TEXT, total INTEGER,
                status TEXT, created TEXT);
            CREATE TABLE IF NOT EXISTS order_items(
                order_id INTEGER, product_id INTEGER, name TEXT,
                price INTEGER, qty INTEGER);
            CREATE TABLE IF NOT EXISTS debts(
                id INTEGER PRIMARY KEY AUTOINCREMENT, customer TEXT, phone TEXT,
                amount INTEGER, due TEXT, paid INTEGER DEFAULT 0,
                created TEXT, last_reminded TEXT);
            """
        )
        if c.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
            seed_products(c)


def seed_products(c: sqlite3.Connection) -> None:
    data = json.loads(PRODUCTS_PATH.read_text(encoding="utf-8"))
    for p in data:
        c.execute(
            "INSERT INTO products(category,name,price,unit) VALUES(?,?,?,?)",
            (p["category"], p["name"], p["price"], p["unit"]),
        )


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
        for u in c.execute("SELECT * FROM users WHERE phone IS NOT NULL"):
            if norm_phone(u["phone"]) == key:
                return u
    return None


# ---------- Katalog va savat ----------
def categories() -> list[str]:
    with conn() as c:
        return [r[0] for r in c.execute(
            "SELECT DISTINCT category FROM products WHERE in_stock=1 ORDER BY category")]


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
            "INSERT INTO cart VALUES(?,?,?) ON CONFLICT(tg_id,product_id) "
            "DO UPDATE SET qty=qty+excluded.qty", (tg_id, pid, qty))
        c.execute("DELETE FROM cart WHERE qty<=0")
        row = c.execute("SELECT qty FROM cart WHERE tg_id=? AND product_id=?",
                        (tg_id, pid)).fetchone()
        return row["qty"] if row else 0


def cart_items(tg_id: int):
    with conn() as c:
        return c.execute(
            "SELECT p.id, p.name, p.price, p.unit, ct.qty, p.price*ct.qty AS sum "
            "FROM cart ct JOIN products p ON p.id=ct.product_id WHERE ct.tg_id=?",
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
    total = sum(i["sum"] for i in items)
    with conn() as c:
        cur = c.execute(
            "INSERT INTO orders(tg_id,name,phone,delivery,address,total,status,created) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (tg_id, name, phone, delivery, address, total, "new", now()))
        oid = cur.lastrowid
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
    due = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d")
    with conn() as c:
        return c.execute(
            "INSERT INTO debts(customer,phone,amount,due,created) VALUES(?,?,?,?,?)",
            (customer, phone, amount, due, now())).lastrowid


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
    today = datetime.now().strftime("%Y-%m-%d")
    limit = (datetime.now() - timedelta(days=every_days)).strftime("%Y-%m-%d %H:%M:%S")
    with conn() as c:
        return c.execute(
            "SELECT * FROM debts WHERE paid=0 AND due<=? "
            "AND (last_reminded IS NULL OR last_reminded<=?)", (today, limit)).fetchall()


# ---------- Hisobot ----------
def day_report(day: str | None = None) -> dict:
    day = day or datetime.now().strftime("%Y-%m-%d")
    with conn() as c:
        o = c.execute(
            "SELECT COUNT(*) n, COALESCE(SUM(total),0) s FROM orders "
            "WHERE created LIKE ? AND status!='cancel'", (day + "%",)).fetchone()
        top = c.execute(
            "SELECT oi.name, SUM(oi.qty) q FROM order_items oi JOIN orders o "
            "ON o.id=oi.order_id WHERE o.created LIKE ? AND o.status!='cancel' "
            "GROUP BY oi.name ORDER BY q DESC LIMIT 3", (day + "%",)).fetchall()
        d = c.execute("SELECT COUNT(*) n, COALESCE(SUM(amount),0) s FROM debts "
                      "WHERE paid=0").fetchone()
        overdue = c.execute("SELECT COUNT(*) FROM debts WHERE paid=0 AND due<?",
                            (day,)).fetchone()[0]
        new_users = c.execute("SELECT COUNT(*) FROM users WHERE created LIKE ?",
                              (day + "%",)).fetchone()[0]
    return {
        "day": day, "orders": o["n"], "revenue": o["s"],
        "top": [(r["name"], r["q"]) for r in top],
        "debt_count": d["n"], "debt_sum": d["s"], "overdue": overdue,
        "new_users": new_users,
    }


def export_rows():
    with conn() as c:
        orders_ = c.execute("SELECT * FROM orders ORDER BY id").fetchall()
        debts_ = c.execute("SELECT * FROM debts ORDER BY id").fetchall()
    return orders_, debts_
