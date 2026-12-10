import sqlite3, os
from werkzeug.security import generate_password_hash

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "queue.db")
SERVICES = {"General OPD": "A", "Dental": "B", "Cardiology": "C"}

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db():
    with get_db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL, password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'staff');
        CREATE TABLE IF NOT EXISTS tokens(
            id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE NOT NULL,
            service TEXT NOT NULL, customer_name TEXT DEFAULT 'Walk-in',
            status TEXT NOT NULL DEFAULT 'waiting',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP, completed_at TEXT);
        CREATE TABLE IF NOT EXISTS queue_log(
            id INTEGER PRIMARY KEY AUTOINCREMENT, people INTEGER NOT NULL,
            logged_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS appointments(
            id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL,
            patient_name TEXT NOT NULL, service TEXT NOT NULL, appointment_date TEXT NOT NULL,
            appointment_time TEXT NOT NULL, notes TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Booked', created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS feedback(
            id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL,
            rating INTEGER NOT NULL, message TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS notifications(
            id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL,
            title TEXT NOT NULL, message TEXT NOT NULL, is_read INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS user_settings(
            username TEXT PRIMARY KEY, email TEXT DEFAULT '', notifications_enabled INTEGER NOT NULL DEFAULT 1);
        """)
        # Safe migration for earlier queue.db versions without deleting user data.
        cols = {r["name"] for r in db.execute("PRAGMA table_info(tokens)")}
        if "code" not in cols:
            db.execute("ALTER TABLE tokens ADD COLUMN code TEXT")
            if "token_number" in cols:
                db.execute("UPDATE tokens SET code=CAST(token_number AS TEXT) WHERE code IS NULL")
            db.execute("UPDATE tokens SET code='OLD-' || id WHERE code IS NULL OR code='' ")
        if "service" not in cols:
            db.execute("ALTER TABLE tokens ADD COLUMN service TEXT NOT NULL DEFAULT 'General OPD'")
        if "status" not in cols:
            db.execute("ALTER TABLE tokens ADD COLUMN status TEXT NOT NULL DEFAULT 'waiting'")
        if "created_at" not in cols:
            db.execute("ALTER TABLE tokens ADD COLUMN created_at TEXT")
            db.execute("UPDATE tokens SET created_at=CURRENT_TIMESTAMP WHERE created_at IS NULL")
        if "completed_at" not in cols:
            db.execute("ALTER TABLE tokens ADD COLUMN completed_at TEXT")
        if "customer_name" not in cols:
            db.execute("ALTER TABLE tokens ADD COLUMN customer_name TEXT DEFAULT 'Walk-in'")
        # Normalize status labels from older builds to the lowercase values used here.
        db.execute("""UPDATE tokens SET status=CASE lower(status)
            WHEN 'waiting' THEN 'waiting' WHEN 'serving' THEN 'serving'
            WHEN 'completed' THEN 'done' WHEN 'complete' THEN 'done' WHEN 'done' THEN 'done'
            ELSE lower(status) END""")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_tokens_code ON tokens(code)")
        if not db.execute("SELECT 1 FROM users").fetchone():
            db.execute("INSERT INTO users(username,full_name,password_hash,role) VALUES(?,?,?,?)",
                       ("admin", "Samvead Yadav", generate_password_hash("admin123"), "admin"))
            db.execute("INSERT INTO users(username,full_name,password_hash,role) VALUES(?,?,?,?)",
                       ("staff", "Front Desk", generate_password_hash("staff123"), "staff"))

def next_token(service, username=None, customer_name="Walk-in"):
    prefix = SERVICES.get(service, "A")
    with get_db() as db:
        n = db.execute("SELECT COUNT(*) FROM tokens WHERE code LIKE ?", (prefix + "-%",)).fetchone()[0]
        code = f"{prefix}-{100+n+1}"
        db.execute("INSERT INTO tokens(code,service,customer_name) VALUES(?,?,?)",
                   (code, service, (customer_name or "Walk-in").strip()[:80]))
        if username:
            db.execute("INSERT INTO notifications(username,title,message) VALUES(?,?,?)",
                       (username, "New token created", f"Token {code} registered for {service}."))
    return code

def service_counts():
    with get_db() as db:
        rows=db.execute("SELECT service,COUNT(*) c FROM tokens WHERE status='waiting' GROUP BY service").fetchall()
    have={r["service"]:r["c"] for r in rows}
    return {s:have.get(s,0) for s in SERVICES}

def serving_token():
    with get_db() as db:
        r=db.execute("SELECT code FROM tokens WHERE status='serving' ORDER BY id DESC LIMIT 1").fetchone()
    return r["code"] if r else "--"

def call_next(service=None):
    with get_db() as db:
        current=db.execute("SELECT code FROM tokens WHERE status='serving' ORDER BY id DESC LIMIT 1").fetchone()
        if current:
            db.execute("UPDATE tokens SET status='done', completed_at=CURRENT_TIMESTAMP WHERE code=?",(current["code"],))
        q="SELECT id,code FROM tokens WHERE status='waiting'"+(" AND service=?" if service else "")+" ORDER BY id LIMIT 1"
        row=db.execute(q,(service,) if service else ()).fetchone()
        if row:
            db.execute("UPDATE tokens SET status='serving' WHERE id=?",(row["id"],))
            db.execute("INSERT INTO notifications(username,title,message) SELECT username,'Token now serving',? FROM users",
                       (f"Token {row['code']} is now being served.",))
        return row["code"] if row else None

def complete_token(code):
    with get_db() as db:
        cur=db.execute("UPDATE tokens SET status='done',completed_at=CURRENT_TIMESTAMP WHERE code=? AND status!='done'",(code.upper(),))
        return cur.rowcount > 0

def log_people(n):
    with get_db() as db: db.execute("INSERT INTO queue_log(people) VALUES(?)",(int(n),))

def hourly_average():
    with get_db() as db:
        rows=db.execute("""SELECT CAST(strftime('%H',created_at,'localtime') AS INT) h,COUNT(*) c
                           FROM tokens WHERE date(created_at,'localtime')=date('now','localtime') GROUP BY h""").fetchall()
    return {r["h"]:int(r["c"]) for r in rows}

def total_today():
    with get_db() as db:
        return db.execute("SELECT COUNT(*) FROM tokens WHERE date(created_at,'localtime')=date('now','localtime')").fetchone()[0]

def report_summary():
    with get_db() as db:
        return {r["status"]:r["c"] for r in db.execute("SELECT status,COUNT(*) c FROM tokens WHERE date(created_at,'localtime')=date('now','localtime') GROUP BY status")}


def dashboard_summary():
    with get_db() as con:
        today = con.execute("""SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN status='waiting' THEN 1 ELSE 0 END) AS waiting,
            SUM(CASE WHEN status='serving' THEN 1 ELSE 0 END) AS serving,
            SUM(CASE WHEN status='done' THEN 1 ELSE 0 END) AS completed
            FROM tokens WHERE date(created_at)=date('now','localtime')""").fetchone()
        # Estimate using earlier waiting tokens in the same service.
        avg = con.execute("""SELECT AVG(
            CASE WHEN completed_at IS NOT NULL
            THEN (julianday(completed_at)-julianday(created_at))*1440 END)
            FROM tokens WHERE date(created_at)=date('now','localtime')""").fetchone()[0]
        rows = con.execute("""SELECT code, customer_name, service, status, created_at
            FROM tokens WHERE status IN ('waiting','serving')
            ORDER BY CASE status WHEN 'serving' THEN 0 ELSE 1 END, id""").fetchall()
    return {
        "total": int(today["total"] or 0), "waiting": int(today["waiting"] or 0),
        "serving_count": int(today["serving"] or 0), "completed": int(today["completed"] or 0),
        "average_wait": round(float(avg or 0), 1), "queue": [dict(r) for r in rows]
    }
