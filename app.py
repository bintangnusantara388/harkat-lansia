from contextlib import closing
from datetime import date, datetime
import os
import sqlite3
import tempfile
from flask import Flask, flash, redirect, render_template, request, url_for

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-me")


def _default_db_path():
    """Choose a writable default SQLite path across Docker, local, and serverless."""
    env_db = os.getenv("DB_PATH")
    if env_db:
        return env_db
    if os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
        return os.path.join(tempfile.gettempdir(), "harkat.db")
    return "/data/harkat.db"


DB = _default_db_path()

ELDER_CATEGORIES = [
    "Mandiri",
    "Membutuhkan dukungan",
    "Rentan/Dependen",
    "Kondisi Krisis",
]

PRIORITY_CATEGORIES = ("Rentan/Dependen", "Kondisi Krisis")

SERVICE_KINDS = [
    "Kunjungan sosial",
    "Pendampingan kesehatan",
    "Transportasi",
    "Bantuan kebutuhan harian",
    "Home care",
    "Aktivitas komunitas",
    "Perlindungan/darurat",
]

SERVICE_STATUSES = ["Baru", "Diproses", "Dirujuk", "Selesai"]

HELPER_ROLES = [
    "Kader",
    "Relawan",
    "Caregiver",
    "Tenaga kesehatan",
    "Koordinator komunitas",
]


def get_conn():
    """Open a configured SQLite connection, falling back to temp dir if /data is read-only."""
    global DB
    db_dir = os.path.dirname(os.path.abspath(DB))
    try:
        os.makedirs(db_dir, exist_ok=True)
    except OSError:
        if DB == "/data/harkat.db":
            DB = os.path.join(tempfile.gettempdir(), "harkat.db")
            os.makedirs(os.path.dirname(os.path.abspath(DB)), exist_ok=True)
        else:
            raise
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    return c


def _ensure_column(c, table, column, col_type):
    existing = {row["name"] for row in c.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in existing:
        c.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")


def init_db():
    """Initialize tables and safely apply additive schema upgrades."""
    with closing(get_conn()) as c:
        with c:
            c.execute(
                """
                CREATE TABLE IF NOT EXISTS elders(
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    age INTEGER,
                    phone TEXT,
                    address TEXT,
                    category TEXT,
                    needs TEXT,
                    created_at TEXT
                )
                """
            )
            c.execute(
                """
                CREATE TABLE IF NOT EXISTS services(
                    id INTEGER PRIMARY KEY,
                    elder_id INTEGER,
                    kind TEXT,
                    detail TEXT,
                    status TEXT,
                    assigned TEXT,
                    date TEXT,
                    created_at TEXT
                )
                """
            )
            c.execute(
                """
                CREATE TABLE IF NOT EXISTS helpers(
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    role TEXT,
                    phone TEXT,
                    area TEXT,
                    created_at TEXT
                )
                """
            )
            _ensure_column(c, "elders", "created_at", "TEXT")
            _ensure_column(c, "services", "created_at", "TEXT")
            _ensure_column(c, "helpers", "created_at", "TEXT")


init_db()


@app.before_request
def ensure_db_ready():
    """Ensure SQLite tables exist if ephemeral storage was reset."""
    if not os.path.exists(DB):
        init_db()


def _parse_age(raw_age):
    """Validate optional age input; returns (int|None, error_msg|None)."""
    val = (raw_age or "").strip()
    if not val:
        return None, None
    try:
        age = int(val)
    except ValueError:
        return None, "Usia harus berupa angka bulat."
    if age < 0 or age > 130:
        return None, "Usia harus berada di antara 0 hingga 130 tahun."
    return age, None


def _badge_class(value):
    """Map category/status text to CSS badge modifiers."""
    mapping = {
        "Mandiri": "badge-green",
        "Membutuhkan dukungan": "badge-blue",
        "Rentan/Dependen": "badge-amber",
        "Kondisi Krisis": "badge-red",
        "Baru": "badge-blue",
        "Diproses": "badge-amber",
        "Dirujuk": "badge-purple",
        "Selesai": "badge-green",
    }
    return mapping.get(value, "badge-neutral")


app.jinja_env.globals.update(
    ELDER_CATEGORIES=ELDER_CATEGORIES,
    SERVICE_KINDS=SERVICE_KINDS,
    SERVICE_STATUSES=SERVICE_STATUSES,
    HELPER_ROLES=HELPER_ROLES,
    badge_class=_badge_class,
    today_iso=lambda: date.today().isoformat(),
)


@app.route("/")
def home():
    with closing(get_conn()) as c:
        total_elders = c.execute("SELECT count(*) FROM elders").fetchone()[0]
        active_services = c.execute(
            "SELECT count(*) FROM services WHERE status != 'Selesai'"
        ).fetchone()[0]
        priority_count = c.execute(
            "SELECT count(*) FROM elders WHERE category IN (?, ?)",
            PRIORITY_CATEGORIES,
        ).fetchone()[0]
        total_helpers = c.execute("SELECT count(*) FROM helpers").fetchone()[0]

        recent = c.execute(
            """
            SELECT s.*, e.name AS elder
            FROM services s
            LEFT JOIN elders e ON e.id = s.elder_id
            ORDER BY s.id DESC
            LIMIT 8
            """
        ).fetchall()

        priority_elders = c.execute(
            """
            SELECT * FROM elders
            WHERE category IN (?, ?)
            ORDER BY CASE category WHEN 'Kondisi Krisis' THEN 0 ELSE 1 END, name
            LIMIT 5
            """,
            PRIORITY_CATEGORIES,
        ).fetchall()

        cat_rows = c.execute(
            "SELECT category, count(*) AS total FROM elders GROUP BY category"
        ).fetchall()
        cat_counts = {cat: 0 for cat in ELDER_CATEGORIES}
        for row in cat_rows:
            if row["category"] in cat_counts:
                cat_counts[row["category"]] = row["total"]

        status_rows = c.execute(
            "SELECT status, count(*) AS total FROM services GROUP BY status"
        ).fetchall()
        status_counts = {st: 0 for st in SERVICE_STATUSES}
        for row in status_rows:
            if row["status"] in status_counts:
                status_counts[row["status"]] = row["total"]

    return render_template(
        "home.html",
        n=total_elders,
        active=active_services,
        priority=priority_count,
        total_helpers=total_helpers,
        recent=recent,
        priority_elders=priority_elders,
        cat_counts=cat_counts,
        status_counts=status_counts,
    )


@app.route("/elders")
def elders():
    q = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    sql = "SELECT * FROM elders WHERE 1=1"
    params = []
    if q:
        like = f"%{q}%"
        sql += " AND (name LIKE ? OR address LIKE ? OR needs LIKE ? OR phone LIKE ?)"
        params.extend([like, like, like, like])
    if category in ELDER_CATEGORIES:
        sql += " AND category = ?"
        params.append(category)
    sql += " ORDER BY CASE category WHEN 'Kondisi Krisis' THEN 0 WHEN 'Rentan/Dependen' THEN 1 WHEN 'Membutuhkan dukungan' THEN 2 ELSE 3 END, name"

    with closing(get_conn()) as c:
        rows = c.execute(sql, params).fetchall()
    return render_template("elders.html", rows=rows, q=q, selected_category=category)


@app.route("/elders/add", methods=["GET", "POST"])
def elder_add():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            flash("Nama lansia wajib diisi.", "error")
            return redirect(url_for("elder_add"))

        age, age_err = _parse_age(request.form.get("age"))
        if age_err:
            flash(age_err, "error")
            return redirect(url_for("elder_add"))

        category = request.form.get("category", "Mandiri")
        if category not in ELDER_CATEGORIES:
            category = "Mandiri"

        with closing(get_conn()) as c:
            with c:
                c.execute(
                    """
                    INSERT INTO elders(name, age, phone, address, category, needs, created_at)
                    VALUES(?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        name,
                        age,
                        request.form.get("phone", "").strip(),
                        request.form.get("address", "").strip(),
                        category,
                        request.form.get("needs", "").strip(),
                        datetime.now().isoformat(timespec="seconds"),
                    ),
                )
        flash("Data lansia berhasil disimpan.", "success")
        return redirect(url_for("elders"))
    return render_template("elder_form.html", elder=None)


@app.route("/elders/<int:elder_id>")
def elder_detail(elder_id):
    with closing(get_conn()) as c:
        elder = c.execute("SELECT * FROM elders WHERE id = ?", (elder_id,)).fetchone()
        if not elder:
            flash("Data lansia tidak ditemukan.", "error")
            return redirect(url_for("elders"))
        services_list = c.execute(
            "SELECT * FROM services WHERE elder_id = ? ORDER BY id DESC",
            (elder_id,),
        ).fetchall()
    return render_template("elder_detail.html", elder=elder, services=services_list)


@app.route("/elders/<int:elder_id>/edit", methods=["GET", "POST"])
def elder_edit(elder_id):
    with closing(get_conn()) as c:
        elder = c.execute("SELECT * FROM elders WHERE id = ?", (elder_id,)).fetchone()
        if not elder:
            flash("Data lansia tidak ditemukan.", "error")
            return redirect(url_for("elders"))

        if request.method == "POST":
            name = request.form.get("name", "").strip()
            if not name:
                flash("Nama lansia wajib diisi.", "error")
                return redirect(url_for("elder_edit", elder_id=elder_id))

            age, age_err = _parse_age(request.form.get("age"))
            if age_err:
                flash(age_err, "error")
                return redirect(url_for("elder_edit", elder_id=elder_id))

            category = request.form.get("category", "Mandiri")
            if category not in ELDER_CATEGORIES:
                category = "Mandiri"

            with c:
                c.execute(
                    """
                    UPDATE elders
                    SET name = ?, age = ?, phone = ?, address = ?, category = ?, needs = ?
                    WHERE id = ?
                    """,
                    (
                        name,
                        age,
                        request.form.get("phone", "").strip(),
                        request.form.get("address", "").strip(),
                        category,
                        request.form.get("needs", "").strip(),
                        elder_id,
                    ),
                )
            flash("Data lansia berhasil diperbarui.", "success")
            return redirect(url_for("elder_detail", elder_id=elder_id))

    return render_template("elder_form.html", elder=elder)


@app.route("/elders/<int:elder_id>/delete", methods=["POST"])
def elder_delete(elder_id):
    with closing(get_conn()) as c:
        with c:
            c.execute("UPDATE services SET elder_id = NULL WHERE elder_id = ?", (elder_id,))
            cur = c.execute("DELETE FROM elders WHERE id = ?", (elder_id,))
        if cur.rowcount == 0:
            flash("Data lansia tidak ditemukan.", "error")
        else:
            flash("Data lansia telah dihapus.", "success")
    return redirect(url_for("elders"))


@app.route("/services", methods=["GET", "POST"])
def services():
    if request.method == "POST":
        elder_id_raw = (request.form.get("elder_id") or "").strip()
        elder_id = int(elder_id_raw) if elder_id_raw.isdigit() else None
        kind = request.form.get("kind", SERVICE_KINDS[0])
        if kind not in SERVICE_KINDS:
            kind = SERVICE_KINDS[0]
        svc_date = (request.form.get("date") or "").strip() or date.today().isoformat()

        with closing(get_conn()) as c:
            if elder_id is not None:
                exists = c.execute("SELECT 1 FROM elders WHERE id = ?", (elder_id,)).fetchone()
                if not exists:
                    elder_id = None
            with c:
                c.execute(
                    """
                    INSERT INTO services(elder_id, kind, detail, status, assigned, date, created_at)
                    VALUES(?, ?, ?, 'Baru', ?, ?, ?)
                    """,
                    (
                        elder_id,
                        kind,
                        request.form.get("detail", "").strip(),
                        request.form.get("assigned", "").strip(),
                        svc_date,
                        datetime.now().isoformat(timespec="seconds"),
                    ),
                )
        flash("Permintaan layanan berhasil dicatat.", "success")
        return redirect(url_for("services"))

    q = request.args.get("q", "").strip()
    status_filter = request.args.get("status", "").strip()
    preselect_elder = request.args.get("elder_id", "").strip()

    sql = """
        SELECT s.*, e.name AS elder
        FROM services s
        LEFT JOIN elders e ON e.id = s.elder_id
        WHERE 1=1
    """
    params = []
    if q:
        like = f"%{q}%"
        sql += " AND (e.name LIKE ? OR s.kind LIKE ? OR s.detail LIKE ? OR s.assigned LIKE ?)"
        params.extend([like, like, like, like])
    if status_filter in SERVICE_STATUSES:
        sql += " AND s.status = ?"
        params.append(status_filter)
    sql += " ORDER BY CASE s.status WHEN 'Baru' THEN 0 WHEN 'Diproses' THEN 1 WHEN 'Dirujuk' THEN 2 ELSE 3 END, s.id DESC"

    with closing(get_conn()) as c:
        rows = c.execute(sql, params).fetchall()
        people = c.execute("SELECT id, name FROM elders ORDER BY name").fetchall()
        helper_names = c.execute("SELECT name, role FROM helpers ORDER BY name").fetchall()

    return render_template(
        "services.html",
        rows=rows,
        people=people,
        helper_names=helper_names,
        q=q,
        selected_status=status_filter,
        preselect_elder=preselect_elder,
    )


@app.route("/services/<int:i>", methods=["POST"])
def status(i):
    new_status = request.form.get("status", "").strip()
    if new_status not in SERVICE_STATUSES:
        flash("Status layanan tidak valid.", "error")
        return redirect(url_for("services"))

    with closing(get_conn()) as c:
        with c:
            cur = c.execute("UPDATE services SET status = ? WHERE id = ?", (new_status, i))
        if cur.rowcount == 0:
            flash("Permintaan layanan tidak ditemukan.", "error")
        else:
            flash(f"Status layanan diperbarui menjadi '{new_status}'.", "success")
    return redirect(url_for("services"))


@app.route("/services/<int:service_id>/edit", methods=["GET", "POST"])
def service_edit(service_id):
    with closing(get_conn()) as c:
        service = c.execute("SELECT * FROM services WHERE id = ?", (service_id,)).fetchone()
        if not service:
            flash("Permintaan layanan tidak ditemukan.", "error")
            return redirect(url_for("services"))

        if request.method == "POST":
            elder_id_raw = (request.form.get("elder_id") or "").strip()
            elder_id = int(elder_id_raw) if elder_id_raw.isdigit() else None
            kind = request.form.get("kind", SERVICE_KINDS[0])
            if kind not in SERVICE_KINDS:
                kind = SERVICE_KINDS[0]
            svc_status = request.form.get("status", "Baru")
            if svc_status not in SERVICE_STATUSES:
                svc_status = "Baru"
            svc_date = (request.form.get("date") or "").strip() or date.today().isoformat()

            with c:
                c.execute(
                    """
                    UPDATE services
                    SET elder_id = ?, kind = ?, detail = ?, status = ?, assigned = ?, date = ?
                    WHERE id = ?
                    """,
                    (
                        elder_id,
                        kind,
                        request.form.get("detail", "").strip(),
                        svc_status,
                        request.form.get("assigned", "").strip(),
                        svc_date,
                        service_id,
                    ),
                )
            flash("Permintaan layanan berhasil diperbarui.", "success")
            return redirect(url_for("services"))

        people = c.execute("SELECT id, name FROM elders ORDER BY name").fetchall()
        helper_names = c.execute("SELECT name, role FROM helpers ORDER BY name").fetchall()

    return render_template(
        "service_form.html",
        service=service,
        people=people,
        helper_names=helper_names,
    )


@app.route("/services/<int:service_id>/delete", methods=["POST"])
def service_delete(service_id):
    with closing(get_conn()) as c:
        with c:
            cur = c.execute("DELETE FROM services WHERE id = ?", (service_id,))
        if cur.rowcount == 0:
            flash("Permintaan layanan tidak ditemukan.", "error")
        else:
            flash("Permintaan layanan telah dihapus.", "success")
    return redirect(url_for("services"))


@app.route("/helpers", methods=["GET", "POST"])
def helpers():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            flash("Nama pendamping wajib diisi.", "error")
            return redirect(url_for("helpers"))

        role = request.form.get("role", HELPER_ROLES[0])
        if role not in HELPER_ROLES:
            role = HELPER_ROLES[0]

        with closing(get_conn()) as c:
            with c:
                c.execute(
                    """
                    INSERT INTO helpers(name, role, phone, area, created_at)
                    VALUES(?, ?, ?, ?, ?)
                    """,
                    (
                        name,
                        role,
                        request.form.get("phone", "").strip(),
                        request.form.get("area", "").strip(),
                        datetime.now().isoformat(timespec="seconds"),
                    ),
                )
        flash("Pendamping berhasil ditambahkan.", "success")
        return redirect(url_for("helpers"))

    q = request.args.get("q", "").strip()
    role_filter = request.args.get("role", "").strip()

    sql = "SELECT * FROM helpers WHERE 1=1"
    params = []
    if q:
        like = f"%{q}%"
        sql += " AND (name LIKE ? OR area LIKE ? OR phone LIKE ?)"
        params.extend([like, like, like])
    if role_filter in HELPER_ROLES:
        sql += " AND role = ?"
        params.append(role_filter)
    sql += " ORDER BY name"

    with closing(get_conn()) as c:
        rows = c.execute(sql, params).fetchall()

    return render_template("helpers.html", rows=rows, q=q, selected_role=role_filter)


@app.route("/helpers/<int:helper_id>/edit", methods=["GET", "POST"])
def helper_edit(helper_id):
    with closing(get_conn()) as c:
        helper = c.execute("SELECT * FROM helpers WHERE id = ?", (helper_id,)).fetchone()
        if not helper:
            flash("Data pendamping tidak ditemukan.", "error")
            return redirect(url_for("helpers"))

        if request.method == "POST":
            name = request.form.get("name", "").strip()
            if not name:
                flash("Nama pendamping wajib diisi.", "error")
                return redirect(url_for("helper_edit", helper_id=helper_id))

            role = request.form.get("role", HELPER_ROLES[0])
            if role not in HELPER_ROLES:
                role = HELPER_ROLES[0]

            with c:
                c.execute(
                    """
                    UPDATE helpers
                    SET name = ?, role = ?, phone = ?, area = ?
                    WHERE id = ?
                    """,
                    (
                        name,
                        role,
                        request.form.get("phone", "").strip(),
                        request.form.get("area", "").strip(),
                        helper_id,
                    ),
                )
            flash("Data pendamping berhasil diperbarui.", "success")
            return redirect(url_for("helpers"))

    return render_template("helper_form.html", helper=helper)


@app.route("/helpers/<int:helper_id>/delete", methods=["POST"])
def helper_delete(helper_id):
    with closing(get_conn()) as c:
        with c:
            cur = c.execute("DELETE FROM helpers WHERE id = ?", (helper_id,))
        if cur.rowcount == 0:
            flash("Data pendamping tidak ditemukan.", "error")
        else:
            flash("Data pendamping telah dihapus.", "success")
    return redirect(url_for("helpers"))


@app.route("/demo/seed", methods=["POST"])
def seed_demo():
    """Populate realistic dummy data when the database has no elders yet."""
    now = datetime.now().isoformat(timespec="seconds")
    today = date.today().isoformat()
    with closing(get_conn()) as c:
        count = c.execute("SELECT count(*) FROM elders").fetchone()[0]
        if count > 0:
            flash("Database sudah berisi data, data contoh tidak ditambahkan ulang.", "info")
            return redirect(url_for("home"))

        with c:
            demo_elders = [
                ("Ibu Siti Aminah", 78, "0812-3456-0001", "RW 03 Melati, Kel. Sukamaju", "Kondisi Krisis", "Tinggal sendiri, pasca rawat inap, butuh pemantauan harian & obat."),
                ("Bapak Hadi Santoso", 74, "0813-4567-0002", "RW 02 Kenanga, Kel. Sukamaju", "Rentan/Dependen", "Mobilitas terbatas (kursi roda), perlu bantuan belanja & fisioterapi ringan."),
                ("Ibu Ratna Dewi", 69, "0815-6789-0003", "RW 01 Mawar, Kel. Sukamaju", "Membutuhkan dukungan", "Perlu pendampingan kontrol rutin puskesmas setiap bulan."),
                ("Bapak Darmo Wijaya", 66, "0817-8901-0004", "RW 04 Anggrek, Kel. Sukamaju", "Mandiri", "Aktif di posyandu lansia dan senam pagi komunitas."),
                ("Ibu Mariyam", 82, "0819-0123-0005", "RW 03 Melati, Kel. Sukamaju", "Rentan/Dependen", "Pendengaran berkurang, butuh kunjungan sosial rutin."),
            ]
            elder_ids = []
            for row in demo_elders:
                cur = c.execute(
                    "INSERT INTO elders(name, age, phone, address, category, needs, created_at) VALUES(?, ?, ?, ?, ?, ?, ?)",
                    (*row, now),
                )
                elder_ids.append(cur.lastrowid)

            demo_helpers = [
                ("Rina Kusuma", "Kader", "0812-1111-2201", "RW 03 Melati"),
                ("Budi Hartono", "Relawan", "0813-2222-3302", "RW 02 Kenanga"),
                ("Sari Lestari", "Caregiver", "0815-3333-4403", "RW 01 & RW 03"),
                ("Ns. Dewanto", "Tenaga kesehatan", "0816-4444-5504", "Puskesmas Sukamaju"),
            ]
            for row in demo_helpers:
                c.execute(
                    "INSERT INTO helpers(name, role, phone, area, created_at) VALUES(?, ?, ?, ?, ?)",
                    (*row, now),
                )

            demo_services = [
                (elder_ids[0], "Home care", "Pemantauan kondisi umum dan pengecekan kebutuhan nutrisi", "Diproses", "Sari Lestari", today),
                (elder_ids[1], "Transportasi", "Antar kontrol ke Puskesmas Sukamaju", "Baru", "Budi Hartono", today),
                (elder_ids[2], "Pendampingan kesehatan", "Pendampingan cek tekanan darah & ambil obat", "Dirujuk", "Ns. Dewanto", today),
                (elder_ids[4], "Kunjungan sosial", "Kunjungan ramah tamah mingguan bersama kader", "Baru", "Rina Kusuma", today),
                (elder_ids[3], "Aktivitas komunitas", "Koordinasi peserta senam lansia RW 04", "Selesai", "Rina Kusuma", today),
            ]
            for row in demo_services:
                c.execute(
                    "INSERT INTO services(elder_id, kind, detail, status, assigned, date, created_at) VALUES(?, ?, ?, ?, ?, ?, ?)",
                    (*row, now),
                )

    flash("Data contoh (demo) berhasil dimuat.", "success")
    return redirect(url_for("home"))


@app.route("/health")
def health():
    return {"status": "ok", "app": "HARKAT LANSIA"}


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    app.run(host="0.0.0.0", port=port)
