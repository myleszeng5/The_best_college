"""
The Best College — Plateforme scolaire
Fichier unique : app.py
Développement : VSCodroid / Termux — Hébergement : Render

Déploiement Render :
- Variable d'environnement FLASK_SECRET_KEY.
- Variable d'environnement ADMIN_PASSWORD (création initiale admin).
- Disque persistant recommandé : surcharger DB_PATH et UPLOAD_DIR.
- Écoute sur 0.0.0.0:$PORT, debug=False.
"""

import os
import sqlite3
import secrets
import uuid
from datetime import datetime, timedelta
from functools import wraps

from flask import (
    Flask, g, session, request, redirect, url_for, flash,
    render_template, abort, send_from_directory,
)
from werkzeug.security import generate_password_hash, check_password_hash
from flask_wtf import CSRFProtect
from jinja2 import DictLoader

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


# ---------------------------------------------------------------------------
# Chemins et configuration
# ---------------------------------------------------------------------------

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
DB_PATH = os.environ.get("DB_PATH") or os.path.join(BASE_DIR, "school.db")
UPLOAD_DIR = os.environ.get("UPLOAD_DIR") or os.path.join(STATIC_DIR, "uploads")
APPS_UPLOAD_DIR = os.path.join(UPLOAD_DIR, "applications")
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(APPS_UPLOAD_DIR, exist_ok=True)

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
MAX_IMAGE_SIZE = 5 * 1024 * 1024
APPLICATION_ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "pdf"}
APPLICATION_MAX_SIZE = 10 * 1024 * 1024

OPTIONS = ["Scientifique", "Commerciale et Gestion", "Littéraire", "Autre"]
DEFAULT_CLASSES = ["1re année", "2e année", "3e année", "4e année"]

STATUS_LABELS = {
    "received": "Reçue",
    "reviewing": "En cours d'examen",
    "incomplete": "Dossier incomplet",
    "accepted": "Acceptée",
    "refused": "Refusée",
}
STATUS_BADGES = {
    "received": "badge-muted",
    "reviewing": "badge-warn",
    "incomplete": "badge-danger",
    "accepted": "badge-ok",
    "refused": "badge-danger",
}


def load_secret_key() -> str:
    key = os.environ.get("FLASK_SECRET_KEY")
    if key:
        return key
    key_file = os.path.join(BASE_DIR, ".secret_key")
    try:
        if os.path.exists(key_file):
            with open(key_file, "r", encoding="utf-8") as f:
                existing = f.read().strip()
                if existing:
                    return existing
        new_key = secrets.token_hex(32)
        with open(key_file, "w", encoding="utf-8") as f:
            f.write(new_key)
        return new_key
    except OSError:
        return secrets.token_hex(32)


app = Flask(__name__)
from werkzeug.middleware.proxy_fix import ProxyFix
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
app.config["SECRET_KEY"] = load_secret_key()
app.config["MAX_CONTENT_LENGTH"] = 40 * 1024 * 1024
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=7)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
CSRFProtect(app)


# ---------------------------------------------------------------------------
# Utilitaires généraux
# ---------------------------------------------------------------------------

def now() -> str:
    return datetime.utcnow().isoformat(timespec="seconds")


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def allowed_extension(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def save_uploaded_image(file_storage):
    if file_storage is None or not file_storage.filename:
        return None
    if not allowed_extension(file_storage.filename):
        raise ValueError("Format d'image non autorisé (JPG, JPEG, PNG, WEBP).")
    stream = file_storage.stream
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(0)
    if size > MAX_IMAGE_SIZE:
        raise ValueError("Image trop volumineuse (5 Mo maximum).")
    ext = file_storage.filename.rsplit(".", 1)[1].lower()
    safe_name = f"{uuid.uuid4().hex}.{ext}"
    file_storage.save(os.path.join(UPLOAD_DIR, safe_name))
    return safe_name


def delete_uploaded_image(filename: str) -> None:
    """Supprime un fichier uniquement s'il est directement dans UPLOAD_DIR."""
    if not filename or not isinstance(filename, str):
        return
    if os.path.basename(filename) != filename or filename in (".", ".."):
        return
    base = os.path.abspath(UPLOAD_DIR)
    target = os.path.abspath(os.path.join(base, filename))
    try:
        if os.path.commonpath([target, base]) != base:
            return
    except ValueError:
        return
    if os.path.isfile(target):
        try:
            os.remove(target)
        except OSError:
            pass


def save_application_document(file_storage):
    """Enregistre un document de candidature (image ou PDF) dans APPS_UPLOAD_DIR."""
    if file_storage is None or not file_storage.filename:
        return None
    ext = file_storage.filename.rsplit(".", 1)[-1].lower() if "." in file_storage.filename else ""
    if ext not in APPLICATION_ALLOWED_EXTENSIONS:
        raise ValueError("Format non autorisé (JPG, JPEG, PNG, WEBP ou PDF).")
    stream = file_storage.stream
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(0)
    if size > APPLICATION_MAX_SIZE:
        raise ValueError("Fichier trop volumineux (10 Mo maximum).")
    safe_name = f"{uuid.uuid4().hex}.{ext}"
    file_storage.save(os.path.join(APPS_UPLOAD_DIR, safe_name))
    return safe_name


def delete_application_document(filename: str) -> None:
    if not filename or not isinstance(filename, str):
        return
    if os.path.basename(filename) != filename or filename in (".", ".."):
        return
    base = os.path.abspath(APPS_UPLOAD_DIR)
    target = os.path.abspath(os.path.join(base, filename))
    try:
        if os.path.commonpath([target, base]) != base:
            return
    except ValueError:
        return
    if os.path.isfile(target):
        try:
            os.remove(target)
        except OSError:
            pass


def get_class_choices(db):
    rows = db.execute("SELECT name FROM classes ORDER BY name").fetchall()
    return [r["name"] for r in rows] or DEFAULT_CLASSES


# ---------------------------------------------------------------------------
# Schéma et initialisation
# ---------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    email TEXT,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'student',
    status TEXT NOT NULL DEFAULT 'pending',
    full_name TEXT,
    birth_date TEXT,
    gender TEXT,
    class_id INTEGER,
    phone TEXT,
    photo TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS classes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    level TEXT,
    description TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS teachers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    email TEXT,
    phone TEXT,
    subject TEXT,
    class_id INTEGER,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS grades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    teacher_id INTEGER,
    subject TEXT,
    score REAL,
    max_score REAL DEFAULT 20,
    term TEXT,
    comment TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    content TEXT,
    image TEXT,
    is_hidden INTEGER DEFAULT 0,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS likes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    UNIQUE(post_id, user_id)
);
CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    content TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS announcements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    content TEXT,
    image TEXT,
    author_id INTEGER,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reference TEXT UNIQUE,
    last_name TEXT NOT NULL,
    first_name TEXT NOT NULL,
    birth_date TEXT NOT NULL,
    gender TEXT NOT NULL,
    parent_name TEXT NOT NULL,
    parent_link TEXT NOT NULL,
    parent_phone TEXT NOT NULL,
    parent_email TEXT,
    address_street TEXT NOT NULL,
    address_city TEXT NOT NULL,
    address_country TEXT NOT NULL,
    address_landmark TEXT,
    phone_primary TEXT NOT NULL,
    phone_secondary TEXT,
    email TEXT,
    class_wish TEXT NOT NULL,
    option_wish TEXT,
    photo_file TEXT,
    birth_certificate_file TEXT,
    bulletins_file TEXT,
    declaration_accepted INTEGER DEFAULT 0,
    signature_name TEXT,
    submitted_date TEXT,
    status TEXT DEFAULT 'received',
    admin_notes TEXT,
    user_id INTEGER,
    created_at TEXT
);
"""


def ensure_column(db, table, column, definition):
    try:
        cols = [r["name"] for r in db.execute(f"PRAGMA table_info({table})").fetchall()]
    except sqlite3.DatabaseError:
        return
    if column not in cols:
        try:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        except sqlite3.DatabaseError:
            pass


def ensure_admin(db):
    admin = db.execute("SELECT id FROM users WHERE role='admin' LIMIT 1").fetchone()
    if admin:
        return
    username = "MylesAdmin"
    existing = db.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
    if existing:
        db.execute(
            "UPDATE users SET role='admin', status='approved' WHERE id=?",
            (existing["id"],),
        )
        return
    password = os.environ.get("ADMIN_PASSWORD") or "Admin@2024!"
    db.execute(
        "INSERT INTO users (username, email, password_hash, role, status, full_name, created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (username, "myleszeng5@gmail.com", generate_password_hash(password),
         "admin", "approved", "MylesAdmin", now()),
    )


def init_db():
    db = get_db()
    db.executescript(SCHEMA)
    ensure_column(db, "users", "photo", "TEXT")
    ensure_column(db, "users", "class_id", "INTEGER")
    ensure_column(db, "users", "full_name", "TEXT")
    ensure_column(db, "users", "birth_date", "TEXT")
    ensure_column(db, "users", "gender", "TEXT")
    ensure_column(db, "users", "phone", "TEXT")
    ensure_column(db, "users", "status", "TEXT DEFAULT 'pending'")
    ensure_column(db, "posts", "image", "TEXT")
    ensure_column(db, "posts", "is_hidden", "INTEGER DEFAULT 0")
    ensure_column(db, "announcements", "image", "TEXT")
    ensure_column(db, "grades", "max_score", "REAL DEFAULT 20")
    ensure_admin(db)
    db.commit()


with app.app_context():
    init_db()


# ---------------------------------------------------------------------------
# Authentification
# ---------------------------------------------------------------------------

@app.before_request
def load_logged_user():
    g.user = None
    uid = session.get("user_id")
    if not uid:
        return
    user = get_db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if user is None:
        session.clear()
        return
    if user["role"] != "admin" and user["status"] != "approved":
        session.clear()
        return
    g.user = user


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.user:
            flash("Veuillez vous connecter.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.user or g.user["role"] != "admin":
            flash("Accès réservé à l'administrateur.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def student_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.user or g.user["role"] != "student":
            flash("Accès réservé aux élèves.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


@app.context_processor
def inject_globals():
    return {
        "STATUS_LABELS": STATUS_LABELS,
        "STATUS_BADGES": STATUS_BADGES,
        "OPTIONS": OPTIONS,
    }


# ---------------------------------------------------------------------------
# Fichiers publics
# ---------------------------------------------------------------------------

@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD_DIR, filename)


# ---------------------------------------------------------------------------
# Espace public
# ---------------------------------------------------------------------------

@app.route("/")
def home():
    db = get_db()
    announcements = db.execute(
        "SELECT * FROM announcements ORDER BY created_at DESC LIMIT 5"
    ).fetchall()
    class_count = db.execute("SELECT COUNT(*) AS c FROM classes").fetchone()["c"]
    student_count = db.execute(
        "SELECT COUNT(*) AS c FROM users WHERE role='student' AND status='approved'"
    ).fetchone()["c"]
    return render_template(
        "home.html",
        announcements=announcements,
        class_count=class_count,
        student_count=student_count,
    )


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/conditions")
def conditions():
    return render_template("conditions.html")


@app.route("/contact")
def contact():
    return render_template("contact.html")


@app.route("/announcements")
def announcements_list():
    items = get_db().execute(
        "SELECT * FROM announcements ORDER BY created_at DESC"
    ).fetchall()
    return render_template("announcements_public.html", announcements=items)


@app.route("/register", methods=["GET", "POST"])
def register():
    db = get_db()
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        email = (request.form.get("email") or "").strip()
        password = request.form.get("password") or ""
        full_name = (request.form.get("full_name") or "").strip()
        birth_date = (request.form.get("birth_date") or "").strip()
        gender = (request.form.get("gender") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        class_id = request.form.get("class_id") or None
        if len(username) < 3 or len(password) < 6 or not full_name:
            flash("Nom d'utilisateur (min 3), mot de passe (min 6) et nom complet requis.", "error")
            return redirect(url_for("register"))
        if db.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone():
            flash("Ce nom d'utilisateur est déjà utilisé.", "error")
            return redirect(url_for("register"))
        db.execute(
            "INSERT INTO users (username, email, password_hash, role, status, full_name, "
            "birth_date, gender, phone, class_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (username, email, generate_password_hash(password), "student", "pending",
             full_name, birth_date, gender, phone, class_id, now()),
        )
        db.commit()
        flash("Inscription envoyée. En attente d'approbation par l'administrateur.", "success")
        return redirect(url_for("login"))
    classes = db.execute("SELECT * FROM classes ORDER BY name").fetchall()
    return render_template("register.html", classes=classes)


# ---------------------------------------------------------------------------
# Inscription en ligne (wizard PDF)
# ---------------------------------------------------------------------------

@app.route("/inscription", methods=["GET", "POST"])
def inscription():
    db = get_db()
    if request.method == "POST":
        form = request.form
        required_fields = [
            ("last_name", "Nom de l'élève"),
            ("first_name", "Prénom de l'élève"),
            ("birth_date", "Date de naissance"),
            ("gender", "Sexe"),
            ("parent_name", "Nom du parent / responsable"),
            ("parent_link", "Lien avec l'élève"),
            ("parent_phone", "Téléphone principal du parent"),
            ("address_street", "Rue / avenue"),
            ("address_city", "Ville / commune"),
            ("address_country", "Pays"),
            ("phone_primary", "Téléphone principal de l'élève"),
            ("class_wish", "Classe souhaitée"),
            ("signature_name", "Signature"),
        ]
        for field, label in required_fields:
            if not (form.get(field) or "").strip():
                flash(f"Le champ « {label} » est obligatoire.", "error")
                return redirect(url_for("inscription"))
        if not form.get("declaration_accepted"):
            flash("Vous devez cocher la case de certification.", "error")
            return redirect(url_for("inscription"))

        try:
            photo_file = save_application_document(request.files.get("photo"))
            birth_cert = save_application_document(request.files.get("birth_certificate"))
            bulletins = save_application_document(request.files.get("bulletins"))
        except ValueError as e:
            flash(str(e), "error")
            return redirect(url_for("inscription"))

        cur = db.execute(
            """INSERT INTO applications
            (last_name, first_name, birth_date, gender,
             parent_name, parent_link, parent_phone, parent_email,
             address_street, address_city, address_country, address_landmark,
             phone_primary, phone_secondary, email,
             class_wish, option_wish,
             photo_file, birth_certificate_file, bulletins_file,
             declaration_accepted, signature_name, submitted_date, created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                form.get("last_name").strip(),
                form.get("first_name").strip(),
                form.get("birth_date").strip(),
                form.get("gender").strip(),
                form.get("parent_name").strip(),
                form.get("parent_link").strip(),
                form.get("parent_phone").strip(),
                (form.get("parent_email") or "").strip() or None,
                form.get("address_street").strip(),
                form.get("address_city").strip(),
                form.get("address_country").strip(),
                (form.get("address_landmark") or "").strip() or None,
                form.get("phone_primary").strip(),
                (form.get("phone_secondary") or "").strip() or None,
                (form.get("email") or "").strip() or None,
                form.get("class_wish").strip(),
                (form.get("option_wish") or "").strip() or None,
                photo_file, birth_cert, bulletins,
                1, form.get("signature_name").strip(),
                now(), now(),
            ),
        )
        aid = cur.lastrowid
        ref = f"BC-{datetime.utcnow().year}-{aid:05d}"
        db.execute("UPDATE applications SET reference=? WHERE id=?", (ref, aid))
        db.commit()
        return redirect(url_for("inscription_confirmation", ref=ref))

    return render_template(
        "inscription.html",
        class_choices=get_class_choices(db),
    )


@app.route("/inscription/confirmation/<ref>")
def inscription_confirmation(ref):
    db = get_db()
    app_row = db.execute("SELECT * FROM applications WHERE reference=?", (ref,)).fetchone()
    if not app_row:
        abort(404)
    return render_template("inscription_confirmation.html", application=app_row)


@app.route("/suivi", methods=["GET", "POST"])
def suivi():
    application = None
    error = None
    if request.method == "POST":
        ref = (request.form.get("reference") or "").strip().upper()
        if not ref:
            error = "Veuillez saisir un numéro de référence."
        else:
            application = get_db().execute(
                "SELECT * FROM applications WHERE reference=?", (ref,)
            ).fetchone()
            if not application:
                error = "Aucune demande trouvée pour cette référence."
    return render_template("suivi.html", application=application, error=error)


# ---------------------------------------------------------------------------
# Authentification
# ---------------------------------------------------------------------------

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        user = get_db().execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            if user["role"] != "admin" and user["status"] != "approved":
                flash("Ce compte n'est pas encore approuvé ou a été suspendu.", "error")
                return redirect(url_for("login"))
            session.clear()
            session.permanent = True
            session["user_id"] = user["id"]
            flash("Connexion réussie.", "success")
            return redirect(url_for("dashboard"))
        flash("Identifiants invalides.", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Vous êtes déconnecté.", "success")
    return redirect(url_for("home"))


@app.route("/dashboard")
@login_required
def dashboard():
    if g.user["role"] == "admin":
        return redirect(url_for("admin_dashboard"))
    return redirect(url_for("student_dashboard"))


# ---------------------------------------------------------------------------
# Espace administrateur
# ---------------------------------------------------------------------------

@app.route("/admin")
@admin_required
def admin_dashboard():
    db = get_db()
    stats = {
        "students": db.execute("SELECT COUNT(*) AS c FROM users WHERE role='student'").fetchone()["c"],
        "pending": db.execute(
            "SELECT COUNT(*) AS c FROM users WHERE role='student' AND status='pending'"
        ).fetchone()["c"],
        "classes": db.execute("SELECT COUNT(*) AS c FROM classes").fetchone()["c"],
        "teachers": db.execute("SELECT COUNT(*) AS c FROM teachers").fetchone()["c"],
        "posts": db.execute("SELECT COUNT(*) AS c FROM posts").fetchone()["c"],
        "announcements": db.execute("SELECT COUNT(*) AS c FROM announcements").fetchone()["c"],
        "applications": db.execute("SELECT COUNT(*) AS c FROM applications").fetchone()["c"],
        "applications_new": db.execute(
            "SELECT COUNT(*) AS c FROM applications WHERE status='received'"
        ).fetchone()["c"],
    }
    pending_students = db.execute(
        "SELECT * FROM users WHERE role='student' AND status='pending' "
        "ORDER BY created_at DESC LIMIT 5"
    ).fetchall()
    return render_template(
        "admin_dashboard.html",
        stats=stats,
        pending_students=pending_students,
    )


@app.route("/admin/students")
@admin_required
def admin_students():
    students = get_db().execute(
        "SELECT u.*, c.name AS class_name FROM users u "
        "LEFT JOIN classes c ON u.class_id=c.id "
        "WHERE u.role='student' ORDER BY u.created_at DESC"
    ).fetchall()
    return render_template("admin_students.html", students=students)


@app.route("/admin/students/<int:sid>")
@admin_required
def admin_student_detail(sid):
    db = get_db()
    student = db.execute(
        "SELECT u.*, c.name AS class_name FROM users u "
        "LEFT JOIN classes c ON u.class_id=c.id "
        "WHERE u.id=? AND u.role='student'", (sid,),
    ).fetchone()
    if not student:
        abort(404)
    grades = db.execute(
        "SELECT * FROM grades WHERE student_id=? ORDER BY created_at DESC", (sid,)
    ).fetchall()
    classes = db.execute("SELECT * FROM classes ORDER BY name").fetchall()
    return render_template(
        "admin_student_detail.html", student=student, grades=grades, classes=classes
    )


@app.route("/admin/students/<int:sid>/approve", methods=["POST"])
@admin_required
def admin_student_approve(sid):
    db = get_db()
    db.execute("UPDATE users SET status='approved' WHERE id=? AND role='student'", (sid,))
    db.commit()
    flash("Inscription approuvée.", "success")
    return redirect(request.referrer or url_for("admin_students"))


@app.route("/admin/students/<int:sid>/suspend", methods=["POST"])
@admin_required
def admin_student_suspend(sid):
    db = get_db()
    db.execute("UPDATE users SET status='suspended' WHERE id=? AND role='student'", (sid,))
    db.commit()
    flash("Compte suspendu.", "success")
    return redirect(request.referrer or url_for("admin_students"))


@app.route("/admin/students/<int:sid>/activate", methods=["POST"])
@admin_required
def admin_student_activate(sid):
    db = get_db()
    db.execute("UPDATE users SET status='approved' WHERE id=? AND role='student'", (sid,))
    db.commit()
    flash("Compte réactivé.", "success")
    return redirect(request.referrer or url_for("admin_students"))


@app.route("/admin/students/<int:sid>/class", methods=["POST"])
@admin_required
def admin_student_set_class(sid):
    db = get_db()
    class_id = request.form.get("class_id") or None
    db.execute("UPDATE users SET class_id=? WHERE id=? AND role='student'", (class_id, sid))
    db.commit()
    flash("Classe mise à jour.", "success")
    return redirect(url_for("admin_student_detail", sid=sid))


@app.route("/admin/classes", methods=["GET", "POST"])
@admin_required
def admin_classes():
    db = get_db()
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        level = (request.form.get("level") or "").strip()
        description = (request.form.get("description") or "").strip()
        if not name:
            flash("Le nom de la classe est requis.", "error")
        else:
            try:
                db.execute(
                    "INSERT INTO classes (name, level, description, created_at) VALUES (?,?,?,?)",
                    (name, level, description, now()),
                )
                db.commit()
                flash("Classe ajoutée.", "success")
            except sqlite3.IntegrityError:
                flash("Une classe avec ce nom existe déjà.", "error")
        return redirect(url_for("admin_classes"))
    classes = db.execute(
        "SELECT c.*, "
        "(SELECT COUNT(*) FROM users u WHERE u.class_id=c.id AND u.role='student') AS student_count "
        "FROM classes c ORDER BY c.name"
    ).fetchall()
    return render_template("admin_classes.html", classes=classes)


@app.route("/admin/classes/<int:cid>/delete", methods=["POST"])
@admin_required
def admin_class_delete(cid):
    db = get_db()
    count = db.execute(
        "SELECT COUNT(*) AS c FROM users WHERE class_id=? AND role='student'", (cid,)
    ).fetchone()["c"]
    if count > 0:
        flash(
            f"Suppression impossible : {count} élève(s) sont encore affectés à cette classe. "
            "Veuillez d'abord les réaffecter.", "error",
        )
        return redirect(url_for("admin_classes"))
    db.execute("DELETE FROM classes WHERE id=?", (cid,))
    db.commit()
    flash("Classe supprimée.", "success")
    return redirect(url_for("admin_classes"))


@app.route("/admin/teachers", methods=["GET", "POST"])
@admin_required
def admin_teachers():
    db = get_db()
    if request.method == "POST":
        full_name = (request.form.get("full_name") or "").strip()
        email = (request.form.get("email") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        subject = (request.form.get("subject") or "").strip()
        class_id = request.form.get("class_id") or None
        if not full_name:
            flash("Le nom complet est requis.", "error")
        else:
            db.execute(
                "INSERT INTO teachers (full_name, email, phone, subject, class_id, created_at) "
                "VALUES (?,?,?,?,?,?)", (full_name, email, phone, subject, class_id, now()),
            )
            db.commit()
            flash("Enseignant ajouté.", "success")
        return redirect(url_for("admin_teachers"))
    teachers = db.execute(
        "SELECT t.*, c.name AS class_name FROM teachers t "
        "LEFT JOIN classes c ON t.class_id=c.id ORDER BY t.full_name"
    ).fetchall()
    classes = db.execute("SELECT * FROM classes ORDER BY name").fetchall()
    return render_template("admin_teachers.html", teachers=teachers, classes=classes)


@app.route("/admin/teachers/<int:tid>/delete", methods=["POST"])
@admin_required
def admin_teacher_delete(tid):
    db = get_db()
    db.execute("DELETE FROM teachers WHERE id=?", (tid,))
    db.commit()
    flash("Enseignant supprimé.", "success")
    return redirect(url_for("admin_teachers"))


@app.route("/admin/grades", methods=["GET", "POST"])
@admin_required
def admin_grades():
    db = get_db()
    if request.method == "POST":
        student_id = request.form.get("student_id")
        teacher_id = request.form.get("teacher_id") or None
        subject = (request.form.get("subject") or "").strip()
        score_raw = request.form.get("score")
        max_raw = request.form.get("max_score") or "20"
        term = (request.form.get("term") or "").strip()
        comment = (request.form.get("comment") or "").strip()
        try:
            score = float(score_raw)
            max_score = float(max_raw) if max_raw else 20.0
        except (TypeError, ValueError):
            flash("Note invalide.", "error")
            return redirect(url_for("admin_grades"))
        if not student_id:
            flash("Sélectionnez un élève.", "error")
            return redirect(url_for("admin_grades"))
        db.execute(
            "INSERT INTO grades (student_id, teacher_id, subject, score, max_score, "
            "term, comment, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (student_id, teacher_id, subject, score, max_score, term, comment, now()),
        )
        db.commit()
        flash("Note ajoutée.", "success")
        return redirect(url_for("admin_grades"))
    grades = db.execute(
        "SELECT gr.*, u.full_name AS student_name, t.full_name AS teacher_name "
        "FROM grades gr LEFT JOIN users u ON gr.student_id=u.id "
        "LEFT JOIN teachers t ON gr.teacher_id=t.id "
        "ORDER BY gr.created_at DESC"
    ).fetchall()
    students = db.execute(
        "SELECT id, full_name, username FROM users WHERE role='student' ORDER BY full_name"
    ).fetchall()
    teachers = db.execute("SELECT id, full_name FROM teachers ORDER BY full_name").fetchall()
    return render_template(
        "admin_grades.html", grades=grades, students=students, teachers=teachers
    )


@app.route("/admin/grades/<int:gid>/delete", methods=["POST"])
@admin_required
def admin_grade_delete(gid):
    db = get_db()
    db.execute("DELETE FROM grades WHERE id=?", (gid,))
    db.commit()
    flash("Note supprimée.", "success")
    return redirect(url_for("admin_grades"))


@app.route("/admin/announcements", methods=["GET", "POST"])
@admin_required
def admin_announcements():
    db = get_db()
    if request.method == "POST":
        title = (request.form.get("title") or "").strip()
        content = (request.form.get("content") or "").strip()
        if not title:
            flash("Le titre est requis.", "error")
            return redirect(url_for("admin_announcements"))
        try:
            image = save_uploaded_image(request.files.get("image"))
        except ValueError as e:
            flash(str(e), "error")
            return redirect(url_for("admin_announcements"))
        db.execute(
            "INSERT INTO announcements (title, content, image, author_id, created_at) "
            "VALUES (?,?,?,?,?)", (title, content, image, g.user["id"], now()),
        )
        db.commit()
        flash("Annonce publiée.", "success")
        return redirect(url_for("admin_announcements"))
    items = db.execute("SELECT * FROM announcements ORDER BY created_at DESC").fetchall()
    return render_template("admin_announcements.html", announcements=items)


@app.route("/admin/announcements/<int:aid>/delete", methods=["POST"])
@admin_required
def admin_announcement_delete(aid):
    db = get_db()
    row = db.execute("SELECT * FROM announcements WHERE id=?", (aid,)).fetchone()
    if not row:
        flash("Annonce introuvable.", "error")
        return redirect(url_for("admin_announcements"))
    delete_uploaded_image(row["image"])
    db.execute("DELETE FROM announcements WHERE id=?", (aid,))
    db.commit()
    flash("Annonce supprimée.", "success")
    return redirect(url_for("admin_announcements"))


@app.route("/admin/moderation")
@admin_required
def admin_moderation():
    posts = get_db().execute(
        "SELECT p.*, u.full_name AS author_name, u.username AS author_username, "
        "(SELECT COUNT(*) FROM likes l WHERE l.post_id=p.id) AS like_count, "
        "(SELECT COUNT(*) FROM comments c WHERE c.post_id=p.id) AS comment_count "
        "FROM posts p LEFT JOIN users u ON p.user_id=u.id ORDER BY p.created_at DESC"
    ).fetchall()
    return render_template("admin_moderation.html", posts=posts)


@app.route("/admin/posts/<int:pid>/hide", methods=["POST"])
@admin_required
def admin_post_hide(pid):
    db = get_db()
    db.execute("UPDATE posts SET is_hidden=1 WHERE id=?", (pid,))
    db.commit()
    flash("Publication masquée.", "success")
    return redirect(url_for("admin_moderation"))


@app.route("/admin/posts/<int:pid>/unhide", methods=["POST"])
@admin_required
def admin_post_unhide(pid):
    db = get_db()
    db.execute("UPDATE posts SET is_hidden=0 WHERE id=?", (pid,))
    db.commit()
    flash("Publication réaffichée.", "success")
    return redirect(url_for("admin_moderation"))


@app.route("/admin/posts/<int:pid>/delete", methods=["POST"])
@admin_required
def admin_post_delete(pid):
    db = get_db()
    post = db.execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()
    if not post:
        flash("Publication introuvable.", "error")
        return redirect(url_for("admin_moderation"))
    delete_uploaded_image(post["image"])
    db.execute("DELETE FROM likes WHERE post_id=?", (pid,))
    db.execute("DELETE FROM comments WHERE post_id=?", (pid,))
    db.execute("DELETE FROM posts WHERE id=?", (pid,))
    db.commit()
    flash("Publication supprimée définitivement.", "success")
    return redirect(url_for("admin_moderation"))


# --- Administration des demandes d'inscription (wizard) -------------------

@app.route("/admin/applications")
@admin_required
def admin_applications():
    db = get_db()
    q = (request.args.get("q") or "").strip()
    status_filter = (request.args.get("status") or "").strip()
    sql = "SELECT * FROM applications WHERE 1=1"
    params = []
    if q:
        sql += " AND (reference LIKE ? OR first_name LIKE ? OR last_name LIKE ? OR parent_name LIKE ?)"
        like = f"%{q}%"
        params.extend([like, like, like, like])
    if status_filter in STATUS_LABELS:
        sql += " AND status=?"
        params.append(status_filter)
    sql += " ORDER BY created_at DESC"
    applications = db.execute(sql, params).fetchall()
    return render_template(
        "admin_applications.html",
        applications=applications, q=q, status_filter=status_filter,
    )


@app.route("/admin/applications/<int:aid>")
@admin_required
def admin_application_detail(aid):
    db = get_db()
    application = db.execute("SELECT * FROM applications WHERE id=?", (aid,)).fetchone()
    if not application:
        abort(404)
    return render_template("admin_application_detail.html", application=application)


@app.route("/admin/applications/<int:aid>/status", methods=["POST"])
@admin_required
def admin_application_status(aid):
    status = (request.form.get("status") or "").strip()
    if status not in STATUS_LABELS:
        flash("Statut invalide.", "error")
        return redirect(url_for("admin_application_detail", aid=aid))
    notes = (request.form.get("admin_notes") or "").strip()
    db = get_db()
    db.execute("UPDATE applications SET status=?, admin_notes=? WHERE id=?",
               (status, notes, aid))
    db.commit()
    flash("Statut mis à jour.", "success")
    return redirect(url_for("admin_application_detail", aid=aid))


@app.route("/admin/applications/<int:aid>/convert", methods=["POST"])
@admin_required
def admin_application_convert(aid):
    db = get_db()
    app_row = db.execute("SELECT * FROM applications WHERE id=?", (aid,)).fetchone()
    if not app_row:
        abort(404)
    if app_row["user_id"]:
        flash("Un compte élève existe déjà pour cette demande.", "error")
        return redirect(url_for("admin_application_detail", aid=aid))
    username = (request.form.get("username") or "").strip()
    password = request.form.get("password") or ""
    if len(username) < 3 or len(password) < 6:
        flash("Nom d'utilisateur (min 3) et mot de passe (min 6) requis.", "error")
        return redirect(url_for("admin_application_detail", aid=aid))
    if db.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone():
        flash("Ce nom d'utilisateur est déjà utilisé.", "error")
        return redirect(url_for("admin_application_detail", aid=aid))
    class_row = db.execute(
        "SELECT id FROM classes WHERE name=?", (app_row["class_wish"],)
    ).fetchone()
    class_id = class_row["id"] if class_row else None
    cur = db.execute(
        "INSERT INTO users (username, email, password_hash, role, status, full_name, "
        "birth_date, gender, phone, class_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            username,
            app_row["email"] or app_row["parent_email"],
            generate_password_hash(password),
            "student", "approved",
            f"{app_row['first_name']} {app_row['last_name']}",
            app_row["birth_date"], app_row["gender"],
            app_row["phone_primary"], class_id, now(),
        ),
    )
    db.execute("UPDATE applications SET user_id=? WHERE id=?", (cur.lastrowid, aid))
    db.commit()
    flash(f"Compte élève créé (utilisateur : {username}).", "success")
    return redirect(url_for("admin_application_detail", aid=aid))


@app.route("/admin/applications/<int:aid>/delete", methods=["POST"])
@admin_required
def admin_application_delete(aid):
    db = get_db()
    app_row = db.execute("SELECT * FROM applications WHERE id=?", (aid,)).fetchone()
    if not app_row:
        abort(404)
    for field in ("photo_file", "birth_certificate_file", "bulletins_file"):
        delete_application_document(app_row[field])
    db.execute("DELETE FROM applications WHERE id=?", (aid,))
    db.commit()
    flash("Demande supprimée.", "success")
    return redirect(url_for("admin_applications"))


@app.route("/admin/applications/<int:aid>/document/<kind>")
@admin_required
def admin_application_document(aid, kind):
    db = get_db()
    application = db.execute("SELECT * FROM applications WHERE id=?", (aid,)).fetchone()
    if not application:
        abort(404)
    field_map = {
        "photo": "photo_file",
        "birth_certificate": "birth_certificate_file",
        "bulletins": "bulletins_file",
    }
    if kind not in field_map:
        abort(404)
    filename = application[field_map[kind]]
    if not filename:
        abort(404)
    return send_from_directory(APPS_UPLOAD_DIR, filename)


# ---------------------------------------------------------------------------
# Espace élève
# ---------------------------------------------------------------------------

@app.route("/student")
@student_required
def student_dashboard():
    db = get_db()
    student = db.execute(
        "SELECT u.*, c.name AS class_name FROM users u "
        "LEFT JOIN classes c ON u.class_id=c.id WHERE u.id=?", (g.user["id"],),
    ).fetchone()
    announcements = db.execute(
        "SELECT * FROM announcements ORDER BY created_at DESC LIMIT 3"
    ).fetchall()
    post_count = db.execute(
        "SELECT COUNT(*) AS c FROM posts WHERE user_id=?", (g.user["id"],)
    ).fetchone()["c"]
    return render_template(
        "student_dashboard.html", student=student,
        announcements=announcements, post_count=post_count,
    )


@app.route("/student/profile")
@student_required
def student_profile():
    student = get_db().execute(
        "SELECT u.*, c.name AS class_name FROM users u "
        "LEFT JOIN classes c ON u.class_id=c.id WHERE u.id=?", (g.user["id"],),
    ).fetchone()
    return render_template("student_profile.html", student=student)


@app.route("/student/grades")
@student_required
def student_grades():
    grades = get_db().execute(
        "SELECT gr.*, t.full_name AS teacher_name FROM grades gr "
        "LEFT JOIN teachers t ON gr.teacher_id=t.id "
        "WHERE gr.student_id=? ORDER BY gr.created_at DESC", (g.user["id"],),
    ).fetchall()
    return render_template("student_grades.html", grades=grades)


# ---------------------------------------------------------------------------
# Communauté
# ---------------------------------------------------------------------------

@app.route("/community")
@login_required
def community():
    db = get_db()
    posts = db.execute(
        "SELECT p.*, u.full_name AS author_name, u.username AS author_username, "
        "(SELECT COUNT(*) FROM likes l WHERE l.post_id=p.id) AS like_count, "
        "(SELECT COUNT(*) FROM comments c WHERE c.post_id=p.id) AS comment_count, "
        "EXISTS(SELECT 1 FROM likes l WHERE l.post_id=p.id AND l.user_id=?) AS liked "
        "FROM posts p LEFT JOIN users u ON p.user_id=u.id "
        "WHERE p.is_hidden=0 OR p.user_id=? ORDER BY p.created_at DESC LIMIT 100",
        (g.user["id"], g.user["id"]),
    ).fetchall()
    comments_by_post = {
        p["id"]: db.execute(
            "SELECT c.*, u.full_name AS author_name FROM comments c "
            "LEFT JOIN users u ON c.user_id=u.id "
            "WHERE c.post_id=? ORDER BY c.created_at ASC", (p["id"],),
        ).fetchall()
        for p in posts
    }
    return render_template(
        "community.html", posts=posts, comments_by_post=comments_by_post
    )


@app.route("/community/post", methods=["POST"])
@login_required
def community_post_create():
    content = (request.form.get("content") or "").strip()
    try:
        image = save_uploaded_image(request.files.get("image"))
    except ValueError as e:
        flash(str(e), "error")
        return redirect(url_for("community"))
    if not content and not image:
        flash("La publication ne peut pas être vide.", "error")
        return redirect(url_for("community"))
    db = get_db()
    db.execute(
        "INSERT INTO posts (user_id, content, image, is_hidden, created_at) "
        "VALUES (?,?,?,0,?)", (g.user["id"], content, image, now()),
    )
    db.commit()
    flash("Publication ajoutée.", "success")
    return redirect(url_for("community"))


@app.route("/community/post/<int:pid>/delete", methods=["POST"])
@login_required
def community_post_delete(pid):
    db = get_db()
    post = db.execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()
    if not post:
        abort(404)
    if post["user_id"] != g.user["id"] and g.user["role"] != "admin":
        flash("Action non autorisée.", "error")
        return redirect(url_for("community"))
    delete_uploaded_image(post["image"])
    db.execute("DELETE FROM likes WHERE post_id=?", (pid,))
    db.execute("DELETE FROM comments WHERE post_id=?", (pid,))
    db.execute("DELETE FROM posts WHERE id=?", (pid,))
    db.commit()
    flash("Publication supprimée.", "success")
    return redirect(url_for("community"))


@app.route("/community/post/<int:pid>/like", methods=["POST"])
@login_required
def community_post_like(pid):
    db = get_db()
    if not db.execute("SELECT id FROM posts WHERE id=?", (pid,)).fetchone():
        abort(404)
    existing = db.execute(
        "SELECT id FROM likes WHERE post_id=? AND user_id=?", (pid, g.user["id"])
    ).fetchone()
    if existing:
        db.execute("DELETE FROM likes WHERE id=?", (existing["id"],))
    else:
        db.execute("INSERT INTO likes (post_id, user_id) VALUES (?,?)", (pid, g.user["id"]))
    db.commit()
    return redirect(url_for("community"))


@app.route("/community/post/<int:pid>/comment", methods=["POST"])
@login_required
def community_post_comment(pid):
    content = (request.form.get("content") or "").strip()
    if not content:
        flash("Le commentaire est vide.", "error")
        return redirect(url_for("community"))
    db = get_db()
    if not db.execute("SELECT id FROM posts WHERE id=?", (pid,)).fetchone():
        abort(404)
    db.execute(
        "INSERT INTO comments (post_id, user_id, content, created_at) VALUES (?,?,?,?)",
        (pid, g.user["id"], content, now()),
    )
    db.commit()
    flash("Commentaire ajouté.", "success")
    return redirect(url_for("community"))


# ---------------------------------------------------------------------------
# Pages d'erreur
# ---------------------------------------------------------------------------

@app.errorhandler(403)
def err_403(_e):
    return render_template("error.html", code=403, message="Accès refusé."), 403


@app.errorhandler(404)
def err_404(_e):
    return render_template("error.html", code=404, message="Page introuvable."), 404


@app.errorhandler(413)
def err_413(_e):
    return render_template(
        "error.html", code=413, message="Le fichier envoyé est trop volumineux."
    ), 413


@app.errorhandler(500)
def err_500(_e):
    return render_template(
        "error.html", code=500, message="Une erreur interne est survenue."
    ), 500


# ---------------------------------------------------------------------------
# Templates HTML embarqués
# ---------------------------------------------------------------------------

BASE_HTML = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{% block title %}The Best College{% endblock %}</title>
<link rel="icon" href="{{ url_for('static', filename='photo.jpg') }}">
<link rel="apple-touch-icon" href="{{ url_for('static', filename='photo.jpg') }}">
<meta property="og:site_name" content="The Best College">
<meta property="og:title" content="The Best College">
<meta property="og:type" content="website">
<meta property="og:image" content="{{ url_for('static', filename='photo.jpg', _external=True) }}">
<meta name="twitter:card" content="summary">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
:root{
  --primary:#E87519; --primary-dark:#c65e10; --primary-light:#fef0e6;
  --text:#292929; --muted:#6b7280; --bg:#ffffff; --card:#ffffff;
  --border:#e5e7eb; --gray:#F3F4F6;
  --danger:#dc2626; --success:#16a34a; --radius:10px;
}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{
  font-family:'Inter',system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;
  background:var(--bg); color:var(--text); font-size:15px; line-height:1.55;
  -webkit-text-size-adjust:100%;
}
a{color:var(--primary);text-decoration:none}
a:hover{text-decoration:underline}
header.topbar{background:#fff;border-bottom:1px solid var(--border);position:sticky;top:0;z-index:50}
.nav-wrap{
  max-width:1200px;margin:0 auto;padding:0 16px;
  display:flex;align-items:center;gap:16px;min-height:60px;flex-wrap:wrap;
}
.brand{font-weight:700;font-size:15.5px;color:var(--text);display:flex;align-items:center;gap:8px}
.brand .dot{width:10px;height:10px;border-radius:50%;background:var(--primary)}
nav.links{display:flex;gap:2px;flex-wrap:wrap;margin-left:auto}
nav.links a{padding:8px 10px;border-radius:8px;color:var(--text);font-weight:500;font-size:13.5px}
nav.links a:hover{background:var(--primary-light);color:var(--primary-dark);text-decoration:none}
main.container{max-width:1200px;margin:0 auto;padding:24px 16px 60px}
footer{text-align:center;padding:28px 16px;color:var(--muted);font-size:13px;border-top:1px solid var(--border);background:#fff}
h1,h2,h3,h4{line-height:1.25;margin:0 0 12px}
h1{font-size:23px;font-weight:700}
h2{font-size:18px;font-weight:600}
h3{font-size:15.5px;font-weight:600}
p{margin:0 0 12px}
.card{background:var(--card);border:1px solid var(--border);border-radius:var(--radius);padding:20px;margin-bottom:16px}
.card h2{margin-top:0}
.grid{display:grid;gap:16px}
.grid-3{grid-template-columns:repeat(3,1fr)}
.grid-2{grid-template-columns:repeat(2,1fr)}
@media(max-width:720px){.grid-3,.grid-2{grid-template-columns:1fr} h1{font-size:20px}}
.form-row{margin-bottom:12px}
.form-row label{display:block;font-weight:500;margin-bottom:6px;font-size:14px}
input[type=text],input[type=email],input[type=password],input[type=date],
input[type=number],input[type=tel],input[type=file],textarea,select{
  width:100%;padding:10px 12px;border:1px solid var(--border);border-radius:8px;
  font-family:inherit;font-size:14px;background:#fff;color:var(--text);
}
input:focus,textarea:focus,select:focus{outline:2px solid var(--primary-light);border-color:var(--primary)}
textarea{min-height:100px;resize:vertical}
.btn{
  display:inline-flex;align-items:center;justify-content:center;gap:6px;
  padding:9px 16px;border-radius:8px;border:1px solid transparent;
  background:var(--primary);color:#fff;font-weight:600;font-size:14px;
  cursor:pointer;font-family:inherit;line-height:1.2;text-decoration:none;
}
.btn:hover{background:var(--primary-dark);text-decoration:none;color:#fff}
.btn-outline{background:#fff;color:var(--text);border-color:var(--border)}
.btn-outline:hover{background:var(--gray);color:var(--text)}
.btn-danger{background:var(--danger);color:#fff}
.btn-danger:hover{background:#b91c1c}
.btn-sm{padding:5px 10px;font-size:12.5px;border-radius:6px}
.btn-block{width:100%}
.badge{display:inline-block;padding:3px 9px;border-radius:999px;font-size:12px;font-weight:500;background:var(--primary-light);color:var(--primary-dark)}
.badge-ok{background:#dcfce7;color:#166534}
.badge-warn{background:#fef3c7;color:#92400e}
.badge-danger{background:#fee2e2;color:#991b1b}
.badge-muted{background:var(--gray);color:#4b5563}
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{padding:10px 12px;text-align:left;border-bottom:1px solid var(--border);vertical-align:middle}
th{font-weight:600;color:var(--muted);font-size:12.5px;text-transform:uppercase;letter-spacing:.03em;background:var(--gray)}
tr:hover td{background:var(--gray)}
.table-wrap{overflow-x:auto;border:1px solid var(--border);border-radius:var(--radius);background:#fff}
.flash{padding:12px 16px;border-radius:8px;margin-bottom:14px;font-size:14px;border:1px solid}
.flash.success{background:#ecfdf5;color:#065f46;border-color:#a7f3d0}
.flash.error{background:#fef2f2;color:#991b1b;border-color:#fecaca}
.flash.info{background:#eff6ff;color:#1e40af;border-color:#bfdbfe}
.muted{color:var(--muted);font-size:13px}
.hero{padding:42px 24px;border-radius:14px;background:var(--gray);border:1px solid var(--border);margin-bottom:24px}
.hero h1{font-size:28px;margin-bottom:10px}
.hero p{font-size:15.5px;color:var(--text);max-width:640px}
@media(max-width:720px){.hero{padding:26px 18px} .hero h1{font-size:22px}}
.stat-card{background:#fff;border:1px solid var(--border);border-radius:var(--radius);padding:18px}
.stat-card .num{font-size:26px;font-weight:700;color:var(--primary);line-height:1.1;margin-bottom:4px}
.stat-card .lbl{color:var(--muted);font-size:13px;font-weight:500}
.post{background:#fff;border:1px solid var(--border);border-radius:var(--radius);padding:16px;margin-bottom:14px}
.post-head{display:flex;align-items:center;gap:10px;margin-bottom:10px}
.post-head .avatar{width:38px;height:38px;border-radius:50%;background:var(--primary-light);color:var(--primary-dark);display:flex;align-items:center;justify-content:center;font-weight:700;font-size:14px}
.post-head .meta{font-size:13px;color:var(--muted)}
.post-body{font-size:14.5px;white-space:pre-wrap;word-wrap:break-word}
.post-body img{max-width:100%;border-radius:8px;margin-top:10px;display:block}
.post-actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px;align-items:center}
.comments{margin-top:12px;border-top:1px solid var(--border);padding-top:12px}
.comment{font-size:13.5px;padding:6px 0;border-bottom:1px dashed var(--border)}
.comment:last-child{border-bottom:0}
.comment .who{font-weight:600;margin-right:6px}
.comment-form{display:flex;gap:8px;margin-top:10px}
.comment-form input{flex:1}
.hidden-post{border-left:3px solid var(--danger)}
.inline-form{display:inline}
.row-actions{display:flex;gap:6px;flex-wrap:wrap}
.tabs{display:flex;gap:6px;margin-bottom:16px;flex-wrap:wrap}
.tabs a{padding:8px 12px;border-radius:8px;background:#fff;border:1px solid var(--border);color:var(--text);font-size:13.5px;font-weight:500}
.tabs a.active{background:var(--primary);color:#fff;border-color:var(--primary)}
.tabs a:hover{text-decoration:none;border-color:var(--primary)}
.btn-row{display:flex;gap:8px;flex-wrap:wrap}
.kv{display:grid;grid-template-columns:200px 1fr;gap:8px 14px;font-size:14px}
.kv .k{color:var(--muted)}
@media(max-width:600px){.kv{grid-template-columns:1fr}.kv .k{margin-top:6px}}

/* Wizard */
.wizard-steps{display:flex;gap:8px;justify-content:center;margin-bottom:22px;flex-wrap:wrap}
.wizard-step{width:38px;height:38px;border-radius:50%;background:var(--gray);color:var(--muted);display:flex;align-items:center;justify-content:center;font-weight:600;font-size:14px;border:2px solid var(--border)}
.wizard-step.active{background:var(--primary);color:#fff;border-color:var(--primary)}
.wizard-step.done{background:var(--primary-light);color:var(--primary-dark);border-color:var(--primary)}
.wizard-nav{display:flex;gap:10px;justify-content:space-between;margin-top:20px;padding-top:16px;border-top:1px solid var(--border);flex-wrap:wrap}
.wizard-panel h2{margin-top:0}
.required{color:var(--danger);margin-left:2px}
.recap{background:var(--gray);border-radius:8px;padding:12px;margin-bottom:12px;font-size:14px}

/* Splash logo et logo de marque */
#splash{position:fixed;inset:0;background:#fff;z-index:9999;display:flex;align-items:center;justify-content:center;transition:opacity .5s}
#splash img{width:170px;height:170px;object-fit:contain;animation:pop .8s ease}
#splash.hide{opacity:0;pointer-events:none}
@keyframes pop{from{transform:scale(.7);opacity:0}to{transform:scale(1);opacity:1}}
.brand img{width:40px;height:40px;object-fit:contain;border-radius:6px}
</style>
</head>
<body>
<div id="splash"><img src="{{ url_for('static', filename='photo.jpg') }}" alt="The Best College"></div>
<script>
window.addEventListener('load',function(){
  setTimeout(function(){document.getElementById('splash').classList.add('hide')},1000);
});
setTimeout(function(){var s=document.getElementById('splash');if(s){s.classList.add('hide')}},4000);
</script>
<header class="topbar">
  <div class="nav-wrap">
    <a href="{{ url_for('home') }}" class="brand"><img src="{{ url_for('static', filename='photo.jpg') }}" alt="Logo">The Best College</a>
    <nav class="links">
      <a href="{{ url_for('home') }}">Accueil</a>
      <a href="{{ url_for('about') }}">Présentation</a>
      <a href="{{ url_for('conditions') }}">Conditions</a>
      <a href="{{ url_for('inscription') }}">Inscription</a>
      <a href="{{ url_for('suivi') }}">Suivi</a>
      <a href="{{ url_for('contact') }}">Contact</a>
      <a href="{{ url_for('announcements_list') }}">Annonces</a>
      {% if g.user %}
        {% if g.user['role'] == 'admin' %}
          <a href="{{ url_for('admin_dashboard') }}">Administration</a>
        {% else %}
          <a href="{{ url_for('student_dashboard') }}">Mon espace</a>
        {% endif %}
        <a href="{{ url_for('community') }}">Communauté</a>
        <a href="{{ url_for('logout') }}">Déconnexion</a>
      {% else %}
        <a href="{{ url_for('login') }}">Connexion</a>
      {% endif %}
    </nav>
  </div>
</header>
<main class="container">
  {% with messages = get_flashed_messages(with_categories=true) %}
    {% for cat, msg in messages %}
      <div class="flash {{ cat }}">{{ msg }}</div>
    {% endfor %}
  {% endwith %}
  {% block content %}{% endblock %}
</main>
<footer>The Best College &middot; République Démocratique du Congo</footer>
</body>
</html>
"""

HOME_HTML = r"""{% extends "base.html" %}
{% block title %}Accueil — The Best College{% endblock %}
{% block content %}
<section class="hero">
  <h1>Bienvenue à The Best College</h1>
  <p>Soumettez votre demande d'inscription en ligne, suivez son traitement et accédez à
  votre espace scolaire depuis un téléphone ou un ordinateur.</p>
  <div class="btn-row" style="margin-top:16px">
    <a href="{{ url_for('inscription') }}" class="btn">Inscription en ligne</a>
    <a href="{{ url_for('suivi') }}" class="btn btn-outline">Suivre ma demande</a>
    <a href="{{ url_for('login') }}" class="btn btn-outline">Se connecter</a>
  </div>
</section>
<div class="grid grid-3" style="margin-bottom:22px">
  <div class="stat-card"><div class="num">{{ student_count }}</div><div class="lbl">Élèves approuvés</div></div>
  <div class="stat-card"><div class="num">{{ class_count }}</div><div class="lbl">Classes actives</div></div>
  <div class="stat-card"><div class="num">{{ announcements|length }}</div><div class="lbl">Annonces récentes</div></div>
</div>
<div class="card">
  <h2>Dernières annonces</h2>
  {% if announcements %}
    {% for a in announcements %}
      <div style="padding:12px 0;border-bottom:1px solid var(--border)">
        <strong>{{ a['title'] }}</strong>
        <div class="muted">{{ a['created_at'] }}</div>
        {% if a['content'] %}
          <p style="margin:6px 0 0">{{ a['content'][:200] }}{% if a['content']|length > 200 %}...{% endif %}</p>
        {% endif %}
      </div>
    {% endfor %}
    <div style="margin-top:14px"><a href="{{ url_for('announcements_list') }}" class="btn btn-outline btn-sm">Voir toutes les annonces</a></div>
  {% else %}
    <p class="muted">Aucune annonce pour le moment.</p>
  {% endif %}
</div>
{% endblock %}
"""

ABOUT_HTML = r"""{% extends "base.html" %}
{% block title %}Présentation — The Best College{% endblock %}
{% block content %}
<h1>Présentation de l'établissement</h1>
<div class="card">
  <h2>Notre mission</h2>
  <p>The Best College est un établissement scolaire de la République Démocratique du Congo
  tourné vers l'excellence académique et le développement personnel des élèves. Notre
  portail numérique permet aux familles de soumettre une demande d'inscription en ligne
  et de suivre son traitement, tout en offrant aux élèves un espace personnel pour
  consulter leurs informations et participer à la vie de la communauté scolaire.</p>
</div>
<div class="grid grid-2">
  <div class="card">
    <h2>Un parcours d'inscription simple</h2>
    <p>Le formulaire est organisé en plusieurs étapes, avec des instructions courtes,
    un indicateur de progression et la possibilité de revenir en arrière avant l'envoi.</p>
  </div>
  <div class="card">
    <h2>Un suivi transparent</h2>
    <p>Chaque demande reçoit un numéro de référence unique permettant de consulter son
    statut à tout moment, sans avoir à contacter l'établissement.</p>
  </div>
</div>
{% endblock %}
"""

CONDITIONS_HTML = r"""{% extends "base.html" %}
{% block title %}Conditions d'admission — The Best College{% endblock %}
{% block content %}
<h1>Conditions d'admission</h1>
<div class="card">
  <p class="muted">Ces informations sont données à titre indicatif et pourront être
  précisées par l'administration de l'établissement (frais, calendrier, pièces
  obligatoires).</p>
  <h2>Cycle concerné</h2>
  <p>Les quatre années des humanités sont ouvertes (1re, 2e, 3e et 4e années).
  Les options actuellement proposées sont : Scientifique, Commerciale et Gestion,
  Littéraire.</p>
  <h2>Documents à joindre à la demande</h2>
  <ul>
    <li>Photo nette de l'élève, visage visible.</li>
    <li>Acte de naissance (copie ou document équivalent).</li>
    <li>Bulletins scolaires précédents (fichiers ou photos lisibles).</li>
  </ul>
  <h2>Formats et tailles</h2>
  <p>Formats acceptés : JPG, JPEG, PNG, WEBP et PDF. Taille maximale : 10 Mo par
  document.</p>
  <h2>Traitement</h2>
  <p>La réception du formulaire ne vaut pas acceptation. L'administration examine
  chaque dossier et met à jour son statut : reçue, en cours d'examen, dossier
  incomplet, acceptée ou refusée.</p>
  <div class="btn-row" style="margin-top:14px">
    <a href="{{ url_for('inscription') }}" class="btn">Déposer une demande</a>
    <a href="{{ url_for('suivi') }}" class="btn btn-outline">Suivre une demande</a>
  </div>
</div>
{% endblock %}
"""

CONTACT_HTML = r"""{% extends "base.html" %}
{% block title %}Contact — The Best College{% endblock %}
{% block content %}
<h1>Contact</h1>
<div class="card">
  <p class="muted">Coordonnées officielles à confirmer par l'établissement.</p>
  <div class="kv">
    <div class="k">Établissement</div><div>The Best College</div>
    <div class="k">Adresse</div><div>République Démocratique du Congo</div>
    <div class="k">Téléphone</div><div>—</div>
    <div class="k">Email</div><div>—</div>
  </div>
</div>
<div class="card">
  <h2>Inscription et suivi</h2>
  <p>Les demandes d'inscription se font uniquement via le formulaire en ligne.
  Le numéro de référence remis en fin de procédure permet de suivre votre dossier.</p>
  <div class="btn-row">
    <a href="{{ url_for('inscription') }}" class="btn">Inscription en ligne</a>
    <a href="{{ url_for('suivi') }}" class="btn btn-outline">Suivi de demande</a>
  </div>
</div>
{% endblock %}
"""

ANNOUNCEMENTS_HTML = r"""{% extends "base.html" %}
{% block title %}Annonces — The Best College{% endblock %}
{% block content %}
<h1>Annonces de l'établissement</h1>
{% if announcements %}
  {% for a in announcements %}
    <div class="card">
      <h2 style="margin-bottom:6px">{{ a['title'] }}</h2>
      <div class="muted" style="margin-bottom:10px">{{ a['created_at'] }}</div>
      {% if a['content'] %}<p style="white-space:pre-wrap">{{ a['content'] }}</p>{% endif %}
      {% if a['image'] %}
        <img src="{{ url_for('uploaded_file', filename=a['image']) }}" alt="Illustration" style="max-width:100%;border-radius:8px;margin-top:8px">
      {% endif %}
    </div>
  {% endfor %}
{% else %}
  <div class="card"><p class="muted">Aucune annonce pour le moment.</p></div>
{% endif %}
{% endblock %}
"""

LOGIN_HTML = r"""{% extends "base.html" %}
{% block title %}Connexion — The Best College{% endblock %}
{% block content %}
<div class="card" style="max-width:440px;margin:20px auto">
  <h1 style="margin-bottom:14px">Connexion</h1>
  <form method="post">
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
    <div class="form-row">
      <label for="username">Nom d'utilisateur</label>
      <input type="text" id="username" name="username" required autocomplete="username">
    </div>
    <div class="form-row">
      <label for="password">Mot de passe</label>
      <input type="password" id="password" name="password" required autocomplete="current-password">
    </div>
    <button type="submit" class="btn btn-block">Se connecter</button>
  </form>
  <p class="muted" style="margin-top:14px">
    Pas encore de compte ? <a href="{{ url_for('inscription') }}">Faire une demande d'inscription</a>.
  </p>
</div>
{% endblock %}
"""

REGISTER_HTML = r"""{% extends "base.html" %}
{% block title %}Créer un compte — The Best College{% endblock %}
{% block content %}
<div class="card" style="max-width:640px;margin:0 auto">
  <h1>Créer un compte élève (accès rapide)</h1>
  <p class="muted">Pour une inscription officielle avec documents et suivi, utilisez
  le <a href="{{ url_for('inscription') }}">formulaire d'inscription en ligne</a>.
  Ce formulaire crée un compte élève simple, soumis à approbation de l'administration.</p>
  <form method="post">
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
    <div class="grid grid-2">
      <div class="form-row">
        <label>Nom d'utilisateur</label>
        <input type="text" name="username" required minlength="3" autocomplete="username">
      </div>
      <div class="form-row">
        <label>Email</label>
        <input type="email" name="email" autocomplete="email">
      </div>
    </div>
    <div class="grid grid-2">
      <div class="form-row">
        <label>Mot de passe</label>
        <input type="password" name="password" required minlength="6" autocomplete="new-password">
      </div>
      <div class="form-row">
        <label>Téléphone</label>
        <input type="tel" name="phone">
      </div>
    </div>
    <div class="form-row">
      <label>Nom complet</label>
      <input type="text" name="full_name" required>
    </div>
    <div class="grid grid-2">
      <div class="form-row">
        <label>Date de naissance</label>
        <input type="date" name="birth_date">
      </div>
      <div class="form-row">
        <label>Sexe</label>
        <select name="gender">
          <option value="">—</option>
          <option value="F">Féminin</option>
          <option value="M">Masculin</option>
        </select>
      </div>
    </div>
    <div class="form-row">
      <label>Classe</label>
      <select name="class_id">
        <option value="">—</option>
        {% for c in classes %}
          <option value="{{ c['id'] }}">{{ c['name'] }}</option>
        {% endfor %}
      </select>
    </div>
    <button type="submit" class="btn btn-block">Envoyer</button>
  </form>
</div>
{% endblock %}
"""

INSCRIPTION_HTML = r"""{% extends "base.html" %}
{% block title %}Inscription en ligne — The Best College{% endblock %}
{% block content %}
<h1>Inscription en ligne</h1>
<p class="muted">Les champs marqués d'une étoile <span class="required">*</span> sont obligatoires.</p>

<form method="post" action="{{ url_for('inscription') }}" enctype="multipart/form-data" id="wizardForm" novalidate>
  <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">

  <div class="wizard-steps">
    <span class="wizard-step active" data-step="1">1</span>
    <span class="wizard-step" data-step="2">2</span>
    <span class="wizard-step" data-step="3">3</span>
    <span class="wizard-step" data-step="4">4</span>
    <span class="wizard-step" data-step="5">5</span>
  </div>

  <div class="card wizard-panel" data-panel="1">
    <h2>Étape 1 — Informations personnelles de l'élève</h2>
    <div class="grid grid-2">
      <div class="form-row">
        <label>Nom <span class="required">*</span></label>
        <input type="text" name="last_name" required>
      </div>
      <div class="form-row">
        <label>Prénom <span class="required">*</span></label>
        <input type="text" name="first_name" required>
      </div>
    </div>
    <div class="grid grid-2">
      <div class="form-row">
        <label>Date de naissance <span class="required">*</span></label>
        <input type="date" name="birth_date" required>
      </div>
      <div class="form-row">
        <label>Sexe <span class="required">*</span></label>
        <select name="gender" required>
          <option value="">— Sélectionner —</option>
          <option value="F">Féminin</option>
          <option value="M">Masculin</option>
        </select>
      </div>
    </div>
  </div>

  <div class="card wizard-panel" data-panel="2" style="display:none">
    <h2>Étape 2 — Parent ou responsable légal</h2>
    <div class="form-row">
      <label>Nom et prénom du parent / responsable <span class="required">*</span></label>
      <input type="text" name="parent_name" required>
    </div>
    <div class="grid grid-2">
      <div class="form-row">
        <label>Lien avec l'élève <span class="required">*</span></label>
        <select name="parent_link" required>
          <option value="">— Sélectionner —</option>
          <option value="Père">Père</option>
          <option value="Mère">Mère</option>
          <option value="Tuteur / responsable légal">Tuteur / responsable légal</option>
        </select>
      </div>
      <div class="form-row">
        <label>Téléphone principal <span class="required">*</span></label>
        <input type="tel" name="parent_phone" required>
      </div>
    </div>
    <div class="form-row">
      <label>Adresse e-mail (facultatif)</label>
      <input type="email" name="parent_email">
    </div>
  </div>

  <div class="card wizard-panel" data-panel="3" style="display:none">
    <h2>Étape 3 — Adresse et coordonnées de l'élève</h2>
    <div class="form-row">
      <label>Rue / avenue <span class="required">*</span></label>
      <input type="text" name="address_street" required>
    </div>
    <div class="grid grid-2">
      <div class="form-row">
        <label>Ville / commune <span class="required">*</span></label>
        <input type="text" name="address_city" required>
      </div>
      <div class="form-row">
        <label>Pays <span class="required">*</span></label>
        <input type="text" name="address_country" required value="République Démocratique du Congo">
      </div>
    </div>
    <div class="form-row">
      <label>Point de repère (facultatif)</label>
      <input type="text" name="address_landmark">
    </div>
    <div class="grid grid-2">
      <div class="form-row">
        <label>Téléphone principal <span class="required">*</span></label>
        <input type="tel" name="phone_primary" required>
      </div>
      <div class="form-row">
        <label>Second numéro (facultatif)</label>
        <input type="tel" name="phone_secondary">
      </div>
    </div>
    <div class="form-row">
      <label>Adresse e-mail (facultatif)</label>
      <input type="email" name="email">
    </div>
  </div>

  <div class="card wizard-panel" data-panel="4" style="display:none">
    <h2>Étape 4 — Informations scolaires</h2>
    <div class="grid grid-2">
      <div class="form-row">
        <label>Classe souhaitée <span class="required">*</span></label>
        <select name="class_wish" required>
          <option value="">— Sélectionner —</option>
          {% for c in class_choices %}
            <option value="{{ c }}">{{ c }}</option>
          {% endfor %}
        </select>
      </div>
      <div class="form-row">
        <label>Option</label>
        <select name="option_wish">
          <option value="">— Sélectionner —</option>
          {% for o in OPTIONS %}
            <option value="{{ o }}">{{ o }}</option>
          {% endfor %}
        </select>
      </div>
    </div>
  </div>

  <div class="card wizard-panel" data-panel="5" style="display:none">
    <h2>Étape 5 — Documents et déclaration</h2>
    <div class="form-row">
      <label>Photo de l'élève (JPG, PNG, WEBP, PDF — 10 Mo max)</label>
      <input type="file" name="photo" accept="image/jpeg,image/png,image/webp,application/pdf">
    </div>
    <div class="form-row">
      <label>Acte de naissance (JPG, PNG, WEBP, PDF — 10 Mo max)</label>
      <input type="file" name="birth_certificate" accept="image/jpeg,image/png,image/webp,application/pdf">
    </div>
    <div class="form-row">
      <label>Bulletins scolaires précédents (JPG, PNG, WEBP, PDF — 10 Mo max)</label>
      <input type="file" name="bulletins" accept="image/jpeg,image/png,image/webp,application/pdf">
    </div>
    <div class="recap">
      <strong>Déclaration du parent / responsable légal</strong>
      <div class="form-row" style="margin-top:8px">
        <label style="display:flex;align-items:flex-start;gap:8px;font-weight:400">
          <input type="checkbox" name="declaration_accepted" value="1" required style="width:auto;margin-top:4px">
          <span>Je certifie que les renseignements fournis dans ce formulaire sont exacts <span class="required">*</span></span>
        </label>
      </div>
      <div class="form-row">
        <label>Nom complet du parent / responsable (signature) <span class="required">*</span></label>
        <input type="text" name="signature_name" required>
      </div>
    </div>
    <p class="muted">En cliquant sur « Envoyer ma demande », vous acceptez que ces informations
    soient utilisées pour l'examen de la demande d'inscription. Vous recevrez un numéro de
    référence à conserver.</p>
  </div>

  <div class="wizard-nav">
    <button type="button" class="btn btn-outline" id="btnPrev" style="display:none">Précédent</button>
    <span style="flex:1"></span>
    <button type="button" class="btn" id="btnNext">Suivant</button>
    <button type="submit" class="btn" id="btnSubmit" style="display:none">Envoyer ma demande</button>
  </div>
</form>

<script>
(function() {
  var currentStep = 1;
  var totalSteps = 5;
  var panels = document.querySelectorAll('.wizard-panel');
  var steps = document.querySelectorAll('.wizard-step');
  var btnPrev = document.getElementById('btnPrev');
  var btnNext = document.getElementById('btnNext');
  var btnSubmit = document.getElementById('btnSubmit');
  function showStep(n) {
    currentStep = n;
    panels.forEach(function(p) {
      p.style.display = (parseInt(p.dataset.panel) === n) ? 'block' : 'none';
    });
    steps.forEach(function(s) {
      var sn = parseInt(s.dataset.step);
      s.classList.toggle('active', sn === n);
      s.classList.toggle('done', sn < n);
    });
    btnPrev.style.display = n > 1 ? 'inline-flex' : 'none';
    btnNext.style.display = n < totalSteps ? 'inline-flex' : 'none';
    btnSubmit.style.display = n === totalSteps ? 'inline-flex' : 'none';
    window.scrollTo({top: 0, behavior: 'smooth'});
  }
  function validateStep(n) {
    var panel = document.querySelector('[data-panel="' + n + '"]');
    var required = panel.querySelectorAll('[required]');
    var ok = true;
    required.forEach(function(f) {
      if (!f.checkValidity()) {
        f.reportValidity();
        ok = false;
      }
    });
    return ok;
  }
  btnNext.addEventListener('click', function() {
    if (validateStep(currentStep)) showStep(currentStep + 1);
  });
  btnPrev.addEventListener('click', function() {
    showStep(currentStep - 1);
  });
  showStep(1);
})();
</script>
{% endblock %}
"""

INSCRIPTION_CONFIRMATION_HTML = r"""{% extends "base.html" %}
{% block title %}Demande envoyée — The Best College{% endblock %}
{% block content %}
<div class="card" style="max-width:680px;margin:20px auto">
  <h1>Demande reçue</h1>
  <p>Merci. Votre demande d'inscription à The Best College a bien été reçue. Veuillez conserver
  votre numéro de référence pour le suivi de votre dossier.</p>
  <div class="recap" style="font-size:16px;text-align:center;padding:18px">
    <div class="muted" style="margin-bottom:6px">Numéro de référence</div>
    <strong style="font-size:22px;letter-spacing:1px">{{ application['reference'] }}</strong>
  </div>
  <div class="kv" style="margin-top:14px">
    <div class="k">Élève</div><div>{{ application['first_name'] }} {{ application['last_name'] }}</div>
    <div class="k">Classe souhaitée</div><div>{{ application['class_wish'] }}</div>
    <div class="k">Statut actuel</div>
    <div><span class="badge {{ STATUS_BADGES[application['status']] }}">{{ STATUS_LABELS[application['status']] }}</span></div>
    <div class="k">Envoyée le</div><div>{{ application['submitted_date'] }}</div>
  </div>
  <p class="muted" style="margin-top:14px">La réception du formulaire ne signifie pas
  automatiquement que l'inscription est acceptée. L'administration doit encore vérifier
  votre dossier.</p>
  <div class="btn-row">
    <a href="{{ url_for('suivi') }}" class="btn">Suivre ma demande</a>
    <a href="{{ url_for('home') }}" class="btn btn-outline">Retour à l'accueil</a>
  </div>
</div>
{% endblock %}
"""

SUIVI_HTML = r"""{% extends "base.html" %}
{% block title %}Suivi de demande — The Best College{% endblock %}
{% block content %}
<h1>Suivi de demande</h1>
<div class="card" style="max-width:640px">
  <p class="muted">Saisissez le numéro de référence reçu après votre inscription.</p>
  <form method="post">
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
    <div class="form-row">
      <label>Numéro de référence</label>
      <input type="text" name="reference" placeholder="Ex : BC-2026-00001" required>
    </div>
    <button type="submit" class="btn">Consulter</button>
  </form>
  {% if error %}<div class="flash error" style="margin-top:14px">{{ error }}</div>{% endif %}
</div>

{% if application %}
  <div class="card" style="max-width:640px">
    <h2>Dossier {{ application['reference'] }}</h2>
    <div class="kv">
      <div class="k">Élève</div><div>{{ application['first_name'] }} {{ application['last_name'] }}</div>
      <div class="k">Classe souhaitée</div><div>{{ application['class_wish'] }}{% if application['option_wish'] %} — {{ application['option_wish'] }}{% endif %}</div>
      <div class="k">Statut</div>
      <div><span class="badge {{ STATUS_BADGES[application['status']] }}">{{ STATUS_LABELS[application['status']] }}</span></div>
      <div class="k">Envoyée le</div><div>{{ application['submitted_date'] }}</div>
      {% if application['admin_notes'] %}
        <div class="k">Message de l'administration</div><div>{{ application['admin_notes'] }}</div>
      {% endif %}
    </div>
  </div>
{% endif %}
{% endblock %}
"""

ADMIN_TABS = r"""
<div class="tabs">
  <a href="{{ url_for('admin_dashboard') }}" {% if active=='dash' %}class="active"{% endif %}>Tableau de bord</a>
  <a href="{{ url_for('admin_applications') }}" {% if active=='apps' %}class="active"{% endif %}>Demandes</a>
  <a href="{{ url_for('admin_students') }}" {% if active=='students' %}class="active"{% endif %}>Élèves</a>
  <a href="{{ url_for('admin_classes') }}" {% if active=='classes' %}class="active"{% endif %}>Classes</a>
  <a href="{{ url_for('admin_teachers') }}" {% if active=='teachers' %}class="active"{% endif %}>Enseignants</a>
  <a href="{{ url_for('admin_grades') }}" {% if active=='grades' %}class="active"{% endif %}>Notes</a>
  <a href="{{ url_for('admin_announcements') }}" {% if active=='ann' %}class="active"{% endif %}>Annonces</a>
  <a href="{{ url_for('admin_moderation') }}" {% if active=='mod' %}class="active"{% endif %}>Modération</a>
</div>
"""

ADMIN_DASHBOARD_HTML = r"""{% extends "base.html" %}
{% block title %}Administration — Tableau de bord{% endblock %}
{% block content %}
""" + ADMIN_TABS + r"""
<h1>Tableau de bord</h1>
<div class="grid grid-3" style="margin-bottom:18px">
  <div class="stat-card"><div class="num">{{ stats['applications'] }}</div><div class="lbl">Demandes d'inscription</div></div>
  <div class="stat-card"><div class="num">{{ stats['applications_new'] }}</div><div class="lbl">Demandes non traitées</div></div>
  <div class="stat-card"><div class="num">{{ stats['students'] }}</div><div class="lbl">Élèves au total</div></div>
  <div class="stat-card"><div class="num">{{ stats['pending'] }}</div><div class="lbl">Comptes en attente</div></div>
  <div class="stat-card"><div class="num">{{ stats['classes'] }}</div><div class="lbl">Classes</div></div>
  <div class="stat-card"><div class="num">{{ stats['announcements'] }}</div><div class="lbl">Annonces</div></div>
</div>
<div class="card">
  <h2>Comptes en attente d'approbation</h2>
  {% if pending_students %}
    <div class="table-wrap">
      <table>
        <thead><tr><th>Nom complet</th><th>Utilisateur</th><th>Date</th><th>Action</th></tr></thead>
        <tbody>
        {% for s in pending_students %}
          <tr>
            <td><a href="{{ url_for('admin_student_detail', sid=s['id']) }}">{{ s['full_name'] or s['username'] }}</a></td>
            <td>{{ s['username'] }}</td>
            <td class="muted">{{ s['created_at'] }}</td>
            <td>
              <form method="post" action="{{ url_for('admin_student_approve', sid=s['id']) }}" class="inline-form">
                <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                <button type="submit" class="btn btn-sm">Approuver</button>
              </form>
            </td>
          </tr>
        {% endfor %}
        </tbody>
      </table>
    </div>
  {% else %}
    <p class="muted">Aucun compte en attente.</p>
  {% endif %}
</div>
{% endblock %}
"""

ADMIN_APPLICATIONS_HTML = r"""{% extends "base.html" %}
{% block title %}Administration — Demandes d'inscription{% endblock %}
{% block content %}
""" + ADMIN_TABS + r"""
<h1>Demandes d'inscription</h1>
<div class="card">
  <form method="get" action="{{ url_for('admin_applications') }}">
    <div class="grid grid-2">
      <div class="form-row">
        <label>Recherche (nom, référence, parent)</label>
        <input type="text" name="q" value="{{ q }}">
      </div>
      <div class="form-row">
        <label>Statut</label>
        <select name="status">
          <option value="">— Tous —</option>
          {% for key, label in STATUS_LABELS.items() %}
            <option value="{{ key }}" {% if status_filter == key %}selected{% endif %}>{{ label }}</option>
          {% endfor %}
        </select>
      </div>
    </div>
    <div class="btn-row">
      <button type="submit" class="btn">Rechercher</button>
      <a href="{{ url_for('admin_applications') }}" class="btn btn-outline">Réinitialiser</a>
    </div>
  </form>
</div>
<div class="table-wrap">
  <table>
    <thead><tr><th>Référence</th><th>Élève</th><th>Classe</th><th>Statut</th><th>Envoyée le</th><th></th></tr></thead>
    <tbody>
      {% for a in applications %}
        <tr>
          <td><strong>{{ a['reference'] or '—' }}</strong></td>
          <td>{{ a['first_name'] }} {{ a['last_name'] }}</td>
          <td>{{ a['class_wish'] }}{% if a['option_wish'] %} — {{ a['option_wish'] }}{% endif %}</td>
          <td><span class="badge {{ STATUS_BADGES[a['status']] }}">{{ STATUS_LABELS[a['status']] }}</span></td>
          <td class="muted">{{ a['created_at'] }}</td>
          <td><a href="{{ url_for('admin_application_detail', aid=a['id']) }}" class="btn btn-sm btn-outline">Ouvrir</a></td>
        </tr>
      {% endfor %}
      {% if not applications %}
        <tr><td colspan="6" class="muted">Aucune demande trouvée.</td></tr>
      {% endif %}
    </tbody>
  </table>
</div>
{% endblock %}
"""

ADMIN_APPLICATION_DETAIL_HTML = r"""{% extends "base.html" %}
{% block title %}Administration — Demande {{ application['reference'] or '' }}{% endblock %}
{% block content %}
""" + ADMIN_TABS + r"""
<h1>Demande {{ application['reference'] or ('#' ~ application['id']) }}</h1>
<div class="card">
  <h2>Informations</h2>
  <div class="kv">
    <div class="k">Statut</div>
    <div><span class="badge {{ STATUS_BADGES[application['status']] }}">{{ STATUS_LABELS[application['status']] }}</span></div>
    <div class="k">Envoyée le</div><div>{{ application['submitted_date'] }}</div>
    <div class="k">Élève</div><div>{{ application['first_name'] }} {{ application['last_name'] }}</div>
    <div class="k">Date de naissance</div><div>{{ application['birth_date'] }}</div>
    <div class="k">Sexe</div><div>{{ application['gender'] }}</div>
    <div class="k">Classe souhaitée</div><div>{{ application['class_wish'] }}</div>
    <div class="k">Option</div><div>{{ application['option_wish'] or '—' }}</div>
    <div class="k">Parent / responsable</div><div>{{ application['parent_name'] }} ({{ application['parent_link'] }})</div>
    <div class="k">Téléphone parent</div><div>{{ application['parent_phone'] }}</div>
    <div class="k">Email parent</div><div>{{ application['parent_email'] or '—' }}</div>
    <div class="k">Adresse</div>
    <div>{{ application['address_street'] }}, {{ application['address_city'] }}, {{ application['address_country'] }}{% if application['address_landmark'] %} — Repère : {{ application['address_landmark'] }}{% endif %}</div>
    <div class="k">Téléphone élève</div><div>{{ application['phone_primary'] }}{% if application['phone_secondary'] %} / {{ application['phone_secondary'] }}{% endif %}</div>
    <div class="k">Email élève</div><div>{{ application['email'] or '—' }}</div>
    <div class="k">Signature</div><div>{{ application['signature_name'] }}</div>
  </div>
</div>

<div class="card">
  <h2>Documents</h2>
  {% if application['photo_file'] %}
    <div class="form-row">
      <label>Photo de l'élève</label>
      <a href="{{ url_for('admin_application_document', aid=application['id'], kind='photo') }}" target="_blank" rel="noopener" class="btn btn-outline btn-sm">Ouvrir le document</a>
    </div>
  {% endif %}
  {% if application['birth_certificate_file'] %}
    <div class="form-row">
      <label>Acte de naissance</label>
      <a href="{{ url_for('admin_application_document', aid=application['id'], kind='birth_certificate') }}" target="_blank" rel="noopener" class="btn btn-outline btn-sm">Ouvrir le document</a>
    </div>
  {% endif %}
  {% if application['bulletins_file'] %}
    <div class="form-row">
      <label>Bulletins scolaires</label>
      <a href="{{ url_for('admin_application_document', aid=application['id'], kind='bulletins') }}" target="_blank" rel="noopener" class="btn btn-outline btn-sm">Ouvrir le document</a>
    </div>
  {% endif %}
  {% if not (application['photo_file'] or application['birth_certificate_file'] or application['bulletins_file']) %}
    <p class="muted">Aucun document joint.</p>
  {% endif %}
</div>

<div class="card">
  <h2>Mise à jour du statut</h2>
  <form method="post" action="{{ url_for('admin_application_status', aid=application['id']) }}">
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
    <div class="form-row">
      <label>Statut</label>
      <select name="status">
        {% for key, label in STATUS_LABELS.items() %}
          <option value="{{ key }}" {% if application['status'] == key %}selected{% endif %}>{{ label }}</option>
        {% endfor %}
      </select>
    </div>
    <div class="form-row">
      <label>Message / note pour la famille (facultatif)</label>
      <textarea name="admin_notes">{{ application['admin_notes'] or '' }}</textarea>
    </div>
    <button type="submit" class="btn">Enregistrer</button>
  </form>
</div>

<div class="card">
  <h2>Compte élève</h2>
  {% if application['user_id'] %}
    <p><span class="badge badge-ok">Compte lié</span>
    <a href="{{ url_for('admin_student_detail', sid=application['user_id']) }}" class="btn btn-sm btn-outline" style="margin-left:8px">Voir l'élève</a></p>
  {% else %}
    <p class="muted">Aucun compte élève lié. Vous pouvez en créer un après acceptation de la demande.</p>
    <form method="post" action="{{ url_for('admin_application_convert', aid=application['id']) }}">
      <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
      <div class="grid grid-2">
        <div class="form-row">
          <label>Nom d'utilisateur</label>
          <input type="text" name="username" required minlength="3" placeholder="ex: jean.dupont">
        </div>
        <div class="form-row">
          <label>Mot de passe initial</label>
          <input type="text" name="password" required minlength="6" placeholder="min 6 caractères">
        </div>
      </div>
      <button type="submit" class="btn">Créer le compte élève</button>
    </form>
  {% endif %}
</div>

<div class="card">
  <h2>Suppression</h2>
  <p class="muted">Supprime définitivement la demande et les documents associés.</p>
  <form method="post" action="{{ url_for('admin_application_delete', aid=application['id']) }}" onsubmit="return confirm('Supprimer définitivement cette demande et ses documents ?');">
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
    <button type="submit" class="btn btn-danger btn-sm">Supprimer la demande</button>
  </form>
</div>
{% endblock %}
"""

ADMIN_STUDENTS_HTML = r"""{% extends "base.html" %}
{% block title %}Administration — Élèves{% endblock %}
{% block content %}
""" + ADMIN_TABS + r"""
<h1>Liste des élèves</h1>
<div class="table-wrap">
  <table>
    <thead><tr><th>Nom complet</th><th>Utilisateur</th><th>Classe</th><th>Statut</th><th>Actions</th></tr></thead>
    <tbody>
      {% for s in students %}
        <tr>
          <td><a href="{{ url_for('admin_student_detail', sid=s['id']) }}">{{ s['full_name'] or s['username'] }}</a></td>
          <td>{{ s['username'] }}</td>
          <td>{{ s['class_name'] or '—' }}</td>
          <td>
            {% if s['status']=='approved' %}<span class="badge badge-ok">Approuvé</span>
            {% elif s['status']=='pending' %}<span class="badge badge-warn">En attente</span>
            {% else %}<span class="badge badge-danger">Suspendu</span>{% endif %}
          </td>
          <td>
            <div class="row-actions">
              {% if s['status'] != 'approved' %}
                <form method="post" action="{{ url_for('admin_student_approve', sid=s['id']) }}" class="inline-form">
                  <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                  <button type="submit" class="btn btn-sm">Approuver</button>
                </form>
              {% endif %}
              {% if s['status'] == 'approved' %}
                <form method="post" action="{{ url_for('admin_student_suspend', sid=s['id']) }}" class="inline-form" onsubmit="return confirm('Suspendre ce compte ?');">
                  <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                  <button type="submit" class="btn btn-sm btn-outline">Suspendre</button>
                </form>
              {% elif s['status'] == 'suspended' %}
                <form method="post" action="{{ url_for('admin_student_activate', sid=s['id']) }}" class="inline-form">
                  <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                  <button type="submit" class="btn btn-sm">Réactiver</button>
                </form>
              {% endif %}
            </div>
          </td>
        </tr>
      {% endfor %}
      {% if not students %}
        <tr><td colspan="5" class="muted">Aucun élève enregistré.</td></tr>
      {% endif %}
    </tbody>
  </table>
</div>
{% endblock %}
"""

ADMIN_STUDENT_DETAIL_HTML = r"""{% extends "base.html" %}
{% block title %}Administration — Élève{% endblock %}
{% block content %}
""" + ADMIN_TABS + r"""
<h1>Fiche élève</h1>
<div class="card">
  <div class="kv">
    <div class="k">Nom complet</div><div>{{ student['full_name'] or '—' }}</div>
    <div class="k">Nom d'utilisateur</div><div>{{ student['username'] }}</div>
    <div class="k">Email</div><div>{{ student['email'] or '—' }}</div>
    <div class="k">Téléphone</div><div>{{ student['phone'] or '—' }}</div>
    <div class="k">Date de naissance</div><div>{{ student['birth_date'] or '—' }}</div>
    <div class="k">Sexe</div><div>{{ student['gender'] or '—' }}</div>
    <div class="k">Classe</div><div>{{ student['class_name'] or '—' }}</div>
    <div class="k">Statut</div>
    <div>
      {% if student['status']=='approved' %}<span class="badge badge-ok">Approuvé</span>
      {% elif student['status']=='pending' %}<span class="badge badge-warn">En attente</span>
      {% else %}<span class="badge badge-danger">Suspendu</span>{% endif %}
    </div>
    <div class="k">Inscrit le</div><div>{{ student['created_at'] }}</div>
  </div>
  <div class="btn-row" style="margin-top:14px">
    {% if student['status'] != 'approved' %}
      <form method="post" action="{{ url_for('admin_student_approve', sid=student['id']) }}">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <button type="submit" class="btn btn-sm">Approuver</button>
      </form>
    {% endif %}
    {% if student['status'] == 'approved' %}
      <form method="post" action="{{ url_for('admin_student_suspend', sid=student['id']) }}" onsubmit="return confirm('Suspendre ce compte ?');">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <button type="submit" class="btn btn-sm btn-outline">Suspendre</button>
      </form>
    {% elif student['status'] == 'suspended' %}
      <form method="post" action="{{ url_for('admin_student_activate', sid=student['id']) }}">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <button type="submit" class="btn btn-sm">Réactiver</button>
      </form>
    {% endif %}
  </div>
</div>

<div class="card">
  <h2>Affecter une classe</h2>
  <form method="post" action="{{ url_for('admin_student_set_class', sid=student['id']) }}">
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
    <div class="grid grid-2">
      <div class="form-row">
        <label>Classe</label>
        <select name="class_id">
          <option value="">— Aucune —</option>
          {% for c in classes %}
            <option value="{{ c['id'] }}" {% if student['class_id'] == c['id'] %}selected{% endif %}>{{ c['name'] }}</option>
          {% endfor %}
        </select>
      </div>
      <div class="form-row" style="align-self:end">
        <button type="submit" class="btn">Mettre à jour</button>
      </div>
    </div>
  </form>
</div>

<div class="card">
  <h2>Notes</h2>
  {% if grades %}
    <div class="table-wrap">
      <table>
        <thead><tr><th>Matière</th><th>Note</th><th>Trimestre</th><th>Date</th></tr></thead>
        <tbody>
        {% for gr in grades %}
          <tr>
            <td>{{ gr['subject'] or '—' }}</td>
            <td>{{ gr['score'] }}/{{ gr['max_score'] or 20 }}</td>
            <td>{{ gr['term'] or '—' }}</td>
            <td class="muted">{{ gr['created_at'] }}</td>
          </tr>
        {% endfor %}
        </tbody>
      </table>
    </div>
  {% else %}
    <p class="muted">Aucune note enregistrée.</p>
  {% endif %}
</div>
{% endblock %}
"""

ADMIN_CLASSES_HTML = r"""{% extends "base.html" %}
{% block title %}Administration — Classes{% endblock %}
{% block content %}
""" + ADMIN_TABS + r"""
<h1>Gestion des classes</h1>
<div class="card">
  <h2>Ajouter une classe</h2>
  <form method="post">
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
    <div class="grid grid-2">
      <div class="form-row">
        <label>Nom de la classe</label>
        <input type="text" name="name" required>
      </div>
      <div class="form-row">
        <label>Niveau</label>
        <input type="text" name="level">
      </div>
    </div>
    <div class="form-row">
      <label>Description</label>
      <textarea name="description"></textarea>
    </div>
    <button type="submit" class="btn">Ajouter</button>
  </form>
</div>
<div class="table-wrap">
  <table>
    <thead><tr><th>ID</th><th>Nom</th><th>Niveau</th><th>Élèves</th><th>Actions</th></tr></thead>
    <tbody>
      {% for c in classes %}
        <tr>
          <td>{{ c['id'] }}</td>
          <td><strong>{{ c['name'] }}</strong></td>
          <td>{{ c['level'] or '—' }}</td>
          <td>{{ c['student_count'] }}</td>
          <td>
            <form method="post" action="{{ url_for('admin_class_delete', cid=c['id']) }}" class="inline-form" onsubmit="return confirm('Supprimer cette classe ? Cette action est définitive.');">
              <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
              <button type="submit" class="btn btn-sm btn-danger" {% if c['student_count'] > 0 %}disabled title="Des élèves sont encore affectés à cette classe"{% endif %}>Supprimer</button>
            </form>
          </td>
        </tr>
      {% endfor %}
      {% if not classes %}
        <tr><td colspan="5" class="muted">Aucune classe enregistrée.</td></tr>
      {% endif %}
    </tbody>
  </table>
</div>
{% endblock %}
"""

ADMIN_TEACHERS_HTML = r"""{% extends "base.html" %}
{% block title %}Administration — Enseignants{% endblock %}
{% block content %}
""" + ADMIN_TABS + r"""
<h1>Gestion des enseignants</h1>
<div class="card">
  <h2>Ajouter un enseignant</h2>
  <form method="post">
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
    <div class="grid grid-2">
      <div class="form-row">
        <label>Nom complet</label>
        <input type="text" name="full_name" required>
      </div>
      <div class="form-row">
        <label>Matière</label>
        <input type="text" name="subject">
      </div>
    </div>
    <div class="grid grid-2">
      <div class="form-row">
        <label>Email</label>
        <input type="email" name="email">
      </div>
      <div class="form-row">
        <label>Téléphone</label>
        <input type="tel" name="phone">
      </div>
    </div>
    <div class="form-row">
      <label>Classe principale</label>
      <select name="class_id">
        <option value="">— Aucune —</option>
        {% for c in classes %}
          <option value="{{ c['id'] }}">{{ c['name'] }}</option>
        {% endfor %}
      </select>
    </div>
    <button type="submit" class="btn">Ajouter</button>
  </form>
</div>
<div class="table-wrap">
  <table>
    <thead><tr><th>Nom</th><th>Matière</th><th>Email</th><th>Téléphone</th><th>Classe</th><th>Actions</th></tr></thead>
    <tbody>
      {% for t in teachers %}
        <tr>
          <td><strong>{{ t['full_name'] }}</strong></td>
          <td>{{ t['subject'] or '—' }}</td>
          <td>{{ t['email'] or '—' }}</td>
          <td>{{ t['phone'] or '—' }}</td>
          <td>{{ t['class_name'] or '—' }}</td>
          <td>
            <form method="post" action="{{ url_for('admin_teacher_delete', tid=t['id']) }}" class="inline-form" onsubmit="return confirm('Supprimer cet enseignant ?');">
              <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
              <button type="submit" class="btn btn-sm btn-danger">Supprimer</button>
            </form>
          </td>
        </tr>
      {% endfor %}
      {% if not teachers %}
        <tr><td colspan="6" class="muted">Aucun enseignant enregistré.</td></tr>
      {% endif %}
    </tbody>
  </table>
</div>
{% endblock %}
"""

ADMIN_GRADES_HTML = r"""{% extends "base.html" %}
{% block title %}Administration — Notes{% endblock %}
{% block content %}
""" + ADMIN_TABS + r"""
<h1>Gestion des notes</h1>
<div class="card">
  <h2>Ajouter une note</h2>
  <form method="post">
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
    <div class="grid grid-2">
      <div class="form-row">
        <label>Élève</label>
        <select name="student_id" required>
          <option value="">— Sélectionner —</option>
          {% for s in students %}
            <option value="{{ s['id'] }}">{{ s['full_name'] or s['username'] }}</option>
          {% endfor %}
        </select>
      </div>
      <div class="form-row">
        <label>Enseignant</label>
        <select name="teacher_id">
          <option value="">— Aucun —</option>
          {% for t in teachers %}
            <option value="{{ t['id'] }}">{{ t['full_name'] }}</option>
          {% endfor %}
        </select>
      </div>
    </div>
    <div class="grid grid-3">
      <div class="form-row">
        <label>Matière</label>
        <input type="text" name="subject">
      </div>
      <div class="form-row">
        <label>Note</label>
        <input type="number" name="score" step="0.01" required>
      </div>
      <div class="form-row">
        <label>Barème</label>
        <input type="number" name="max_score" step="0.01" value="20">
      </div>
    </div>
    <div class="form-row">
      <label>Trimestre</label>
      <input type="text" name="term" placeholder="Ex : Trimestre 1">
    </div>
    <div class="form-row">
      <label>Commentaire</label>
      <textarea name="comment"></textarea>
    </div>
    <button type="submit" class="btn">Ajouter</button>
  </form>
</div>
<div class="table-wrap">
  <table>
    <thead><tr><th>Élève</th><th>Matière</th><th>Note</th><th>Enseignant</th><th>Date</th><th>Actions</th></tr></thead>
    <tbody>
      {% for g in grades %}
        <tr>
          <td>{{ g['student_name'] or '—' }}</td>
          <td>{{ g['subject'] or '—' }}</td>
          <td>{{ g['score'] }}/{{ g['max_score'] or 20 }}</td>
          <td>{{ g['teacher_name'] or '—' }}</td>
          <td class="muted">{{ g['created_at'] }}</td>
          <td>
            <form method="post" action="{{ url_for('admin_grade_delete', gid=g['id']) }}" class="inline-form" onsubmit="return confirm('Supprimer cette note ?');">
              <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
              <button type="submit" class="btn btn-sm btn-danger">Supprimer</button>
            </form>
          </td>
        </tr>
      {% endfor %}
      {% if not grades %}
        <tr><td colspan="6" class="muted">Aucune note enregistrée.</td></tr>
      {% endif %}
    </tbody>
  </table>
</div>
{% endblock %}
"""

ADMIN_ANNOUNCEMENTS_HTML = r"""{% extends "base.html" %}
{% block title %}Administration — Annonces{% endblock %}
{% block content %}
""" + ADMIN_TABS + r"""
<h1>Gestion des annonces</h1>
<div class="card">
  <h2>Publier une annonce</h2>
  <form method="post" enctype="multipart/form-data">
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
    <div class="form-row">
      <label>Titre</label>
      <input type="text" name="title" required>
    </div>
    <div class="form-row">
      <label>Contenu</label>
      <textarea name="content"></textarea>
    </div>
    <div class="form-row">
      <label>Image (facultatif — JPG, PNG, WEBP, 5 Mo max)</label>
      <input type="file" name="image" accept="image/jpeg,image/png,image/webp">
    </div>
    <button type="submit" class="btn">Publier</button>
  </form>
</div>
{% if announcements %}
  {% for a in announcements %}
    <div class="card">
      <h2 style="margin-bottom:6px">{{ a['title'] }}</h2>
      <div class="muted" style="margin-bottom:10px">Publiée le {{ a['created_at'] }}</div>
      {% if a['content'] %}<p style="white-space:pre-wrap">{{ a['content'] }}</p>{% endif %}
      {% if a['image'] %}
        <img src="{{ url_for('uploaded_file', filename=a['image']) }}" alt="Illustration" style="max-width:100%;border-radius:8px;margin:8px 0">
      {% endif %}
      <form method="post" action="{{ url_for('admin_announcement_delete', aid=a['id']) }}" onsubmit="return confirm('Supprimer cette annonce et sa photo ?');">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <button type="submit" class="btn btn-sm btn-danger">Supprimer l'annonce</button>
      </form>
    </div>
  {% endfor %}
{% else %}
  <div class="card"><p class="muted">Aucune annonce pour le moment.</p></div>
{% endif %}
{% endblock %}
"""

ADMIN_MODERATION_HTML = r"""{% extends "base.html" %}
{% block title %}Administration — Modération{% endblock %}
{% block content %}
""" + ADMIN_TABS + r"""
<h1>Modération des publications</h1>
{% if posts %}
  {% for p in posts %}
    <div class="post {% if p['is_hidden'] %}hidden-post{% endif %}">
      <div class="post-head">
        <div class="avatar">{{ (p['author_name'] or p['author_username'] or '?')[:1]|upper }}</div>
        <div>
          <div>
            <strong>{{ p['author_name'] or p['author_username'] }}</strong>
            {% if p['is_hidden'] %}<span class="badge badge-danger">Masquée</span>{% else %}<span class="badge badge-ok">Visible</span>{% endif %}
          </div>
          <div class="meta">{{ p['created_at'] }} · {{ p['like_count'] }} j'aime · {{ p['comment_count'] }} commentaires</div>
        </div>
      </div>
      <div class="post-body">{{ p['content'] }}{% if p['image'] %}<img src="{{ url_for('uploaded_file', filename=p['image']) }}" alt="Photo">{% endif %}</div>
      <div class="post-actions">
        {% if p['is_hidden'] %}
          <form method="post" action="{{ url_for('admin_post_unhide', pid=p['id']) }}" class="inline-form">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
            <button type="submit" class="btn btn-sm btn-outline">Réafficher</button>
          </form>
        {% else %}
          <form method="post" action="{{ url_for('admin_post_hide', pid=p['id']) }}" class="inline-form">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
            <button type="submit" class="btn btn-sm btn-outline">Masquer</button>
          </form>
        {% endif %}
        <form method="post" action="{{ url_for('admin_post_delete', pid=p['id']) }}" class="inline-form" onsubmit="return confirm('Supprimer définitivement cette publication ainsi que ses likes, commentaires et photo ?');">
          <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
          <button type="submit" class="btn btn-sm btn-danger">Supprimer définitivement</button>
        </form>
      </div>
    </div>
  {% endfor %}
{% else %}
  <div class="card"><p class="muted">Aucune publication à modérer.</p></div>
{% endif %}
{% endblock %}
"""

STUDENT_DASHBOARD_HTML = r"""{% extends "base.html" %}
{% block title %}Mon espace — The Best College{% endblock %}
{% block content %}
<h1>Bonjour, {{ student['full_name'] or student['username'] }}</h1>
<div class="grid grid-3" style="margin-bottom:18px">
  <div class="stat-card"><div class="num">{{ post_count }}</div><div class="lbl">Publications</div></div>
  <div class="stat-card"><div class="num">{{ student['class_name'] or '—' }}</div><div class="lbl">Classe</div></div>
  <div class="stat-card"><div class="num">{{ student['status'] }}</div><div class="lbl">Statut</div></div>
</div>
<div class="card">
  <h2>Accès rapide</h2>
  <div class="btn-row">
    <a href="{{ url_for('student_profile') }}" class="btn">Mon profil</a>
    <a href="{{ url_for('student_grades') }}" class="btn btn-outline">Mes notes</a>
    <a href="{{ url_for('community') }}" class="btn btn-outline">Communauté</a>
    <a href="{{ url_for('announcements_list') }}" class="btn btn-outline">Annonces</a>
  </div>
</div>
<div class="card">
  <h2>Dernières annonces</h2>
  {% if announcements %}
    {% for a in announcements %}
      <div style="padding:10px 0;border-bottom:1px solid var(--border)">
        <strong>{{ a['title'] }}</strong>
        <div class="muted">{{ a['created_at'] }}</div>
        {% if a['content'] %}<p style="margin:4px 0 0">{{ a['content'][:200] }}{% if a['content']|length > 200 %}...{% endif %}</p>{% endif %}
      </div>
    {% endfor %}
  {% else %}
    <p class="muted">Aucune annonce pour le moment.</p>
  {% endif %}
</div>
{% endblock %}
"""

STUDENT_PROFILE_HTML = r"""{% extends "base.html" %}
{% block title %}Mon profil — The Best College{% endblock %}
{% block content %}
<h1>Mon profil</h1>
<div class="card">
  <div class="kv">
    <div class="k">Nom complet</div><div>{{ student['full_name'] or '—' }}</div>
    <div class="k">Nom d'utilisateur</div><div>{{ student['username'] }}</div>
    <div class="k">Email</div><div>{{ student['email'] or '—' }}</div>
    <div class="k">Téléphone</div><div>{{ student['phone'] or '—' }}</div>
    <div class="k">Date de naissance</div><div>{{ student['birth_date'] or '—' }}</div>
    <div class="k">Sexe</div><div>{{ student['gender'] or '—' }}</div>
    <div class="k">Classe</div><div>{{ student['class_name'] or '—' }}</div>
    <div class="k">Statut</div><div>{{ student['status'] }}</div>
    <div class="k">Inscrit le</div><div>{{ student['created_at'] }}</div>
  </div>
</div>
{% endblock %}
"""

STUDENT_GRADES_HTML = r"""{% extends "base.html" %}
{% block title %}Mes notes — The Best College{% endblock %}
{% block content %}
<h1>Mes notes</h1>
{% if grades %}
  <div class="table-wrap">
    <table>
      <thead><tr><th>Matière</th><th>Note</th><th>Trimestre</th><th>Enseignant</th><th>Commentaire</th><th>Date</th></tr></thead>
      <tbody>
        {% for g in grades %}
          <tr>
            <td>{{ g['subject'] or '—' }}</td>
            <td><strong>{{ g['score'] }}/{{ g['max_score'] or 20 }}</strong></td>
            <td>{{ g['term'] or '—' }}</td>
            <td>{{ g['teacher_name'] or '—' }}</td>
            <td>{{ g['comment'] or '—' }}</td>
            <td class="muted">{{ g['created_at'] }}</td>
          </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>
{% else %}
  <div class="card"><p class="muted">Aucune note enregistrée pour le moment.</p></div>
{% endif %}
{% endblock %}
"""

COMMUNITY_HTML = r"""{% extends "base.html" %}
{% block title %}Communauté — The Best College{% endblock %}
{% block content %}
<h1>Communauté scolaire</h1>
<div class="card">
  <h2>Nouvelle publication</h2>
  <form method="post" action="{{ url_for('community_post_create') }}" enctype="multipart/form-data">
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
    <div class="form-row">
      <textarea name="content" placeholder="Partagez un message avec la communauté..."></textarea>
    </div>
    <div class="form-row">
      <label>Photo (JPG, PNG, WEBP — 5 Mo max)</label>
      <input type="file" name="image" accept="image/jpeg,image/png,image/webp">
    </div>
    <button type="submit" class="btn">Publier</button>
  </form>
</div>

{% for p in posts %}
  <div class="post {% if p['is_hidden'] %}hidden-post{% endif %}">
    <div class="post-head">
      <div class="avatar">{{ (p['author_name'] or p['author_username'] or '?')[:1]|upper }}</div>
      <div>
        <div>
          <strong>{{ p['author_name'] or p['author_username'] }}</strong>
          {% if p['is_hidden'] %}<span class="badge badge-danger">Masquée</span>{% endif %}
        </div>
        <div class="meta">{{ p['created_at'] }}</div>
      </div>
    </div>
    <div class="post-body">{{ p['content'] }}{% if p['image'] %}<img src="{{ url_for('uploaded_file', filename=p['image']) }}" alt="Photo">{% endif %}</div>
    <div class="post-actions">
      <form method="post" action="{{ url_for('community_post_like', pid=p['id']) }}" class="inline-form">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <button type="submit" class="btn btn-sm {% if not p['liked'] %}btn-outline{% endif %}">J'aime ({{ p['like_count'] }})</button>
      </form>
      <span class="muted">{{ p['comment_count'] }} commentaire(s)</span>
      {% if g.user['id'] == p['user_id'] or g.user['role'] == 'admin' %}
        <form method="post" action="{{ url_for('community_post_delete', pid=p['id']) }}" class="inline-form" onsubmit="return confirm('Supprimer cette publication ?');">
          <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
          <button type="submit" class="btn btn-sm btn-danger">Supprimer</button>
        </form>
      {% endif %}
    </div>
    <div class="comments">
      {% for c in comments_by_post[p['id']] %}
        <div class="comment"><span class="who">{{ c['author_name'] or 'Utilisateur' }}</span>{{ c['content'] }}</div>
      {% endfor %}
      <form method="post" action="{{ url_for('community_post_comment', pid=p['id']) }}" class="comment-form">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <input type="text" name="content" placeholder="Écrire un commentaire..." required>
        <button type="submit" class="btn btn-sm">Envoyer</button>
      </form>
    </div>
  </div>
{% else %}
  <div class="card"><p class="muted">Aucune publication pour le moment.</p></div>
{% endfor %}
{% endblock %}
"""

ERROR_HTML = r"""{% extends "base.html" %}
{% block title %}Erreur {{ code }}{% endblock %}
{% block content %}
<div class="card" style="max-width:560px;margin:30px auto;text-align:center">
  <h1>Erreur {{ code }}</h1>
  <p class="muted">{{ message }}</p>
  <a href="{{ url_for('home') }}" class="btn">Retour à l'accueil</a>
</div>
{% endblock %}
"""


TEMPLATES = {
    "base.html": BASE_HTML,
    "home.html": HOME_HTML,
    "about.html": ABOUT_HTML,
    "conditions.html": CONDITIONS_HTML,
    "contact.html": CONTACT_HTML,
    "announcements_public.html": ANNOUNCEMENTS_HTML,
    "login.html": LOGIN_HTML,
    "register.html": REGISTER_HTML,
    "inscription.html": INSCRIPTION_HTML,
    "inscription_confirmation.html": INSCRIPTION_CONFIRMATION_HTML,
    "suivi.html": SUIVI_HTML,
    "admin_dashboard.html": ADMIN_DASHBOARD_HTML,
    "admin_applications.html": ADMIN_APPLICATIONS_HTML,
    "admin_application_detail.html": ADMIN_APPLICATION_DETAIL_HTML,
    "admin_students.html": ADMIN_STUDENTS_HTML,
    "admin_student_detail.html": ADMIN_STUDENT_DETAIL_HTML,
    "admin_classes.html": ADMIN_CLASSES_HTML,
    "admin_teachers.html": ADMIN_TEACHERS_HTML,
    "admin_grades.html": ADMIN_GRADES_HTML,
    "admin_announcements.html": ADMIN_ANNOUNCEMENTS_HTML,
    "admin_moderation.html": ADMIN_MODERATION_HTML,
    "student_dashboard.html": STUDENT_DASHBOARD_HTML,
    "student_profile.html": STUDENT_PROFILE_HTML,
    "student_grades.html": STUDENT_GRADES_HTML,
    "community.html": COMMUNITY_HTML,
    "error.html": ERROR_HTML,
}

app.jinja_loader = DictLoader(TEMPLATES)


# ---------------------------------------------------------------------------
# Lancement
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)