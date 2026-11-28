import os
import sqlite3
import secrets
import getpass
from pathlib import Path
from functools import wraps
from datetime import timedelta

from markupsafe import Markup
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from flask import (
    Flask, request, redirect, url_for, session,
    render_template_string, flash, abort
)
from flask_wtf.csrf import CSRFProtect


# =========================================================
# CONFIGURATION
# =========================================================

APP_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = APP_DIR / "static" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = APP_DIR / "school.db"
SECRET_FILE = APP_DIR / ".secret_key"

if os.environ.get("FLASK_SECRET_KEY"):
    SECRET_KEY = os.environ["FLASK_SECRET_KEY"]
else:
    if not SECRET_FILE.exists():
        SECRET_FILE.write_text(secrets.token_hex(32), encoding="utf-8")
    SECRET_KEY = SECRET_FILE.read_text(encoding="utf-8").strip()

app = Flask(__name__)
app.secret_key = SECRET_KEY
app.config.update(
    MAX_CONTENT_LENGTH=25 * 1024 * 1024,  # 25 MB maximum per request
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
)

csrf = CSRFProtect(app)

SCHOOL_NAME = "INSTITUT THE BEST COLLEGE"
ADMIN_EMAIL = "myleszeng5@gmail.com"

IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
VIDEO_EXTENSIONS = {"mp4", "webm", "mov"}
ALL_MEDIA_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS


# =========================================================
# DATABASE
# =========================================================

def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def add_column_if_missing(con, table, column, definition):
    columns = [row["name"] for row in con.execute(f"PRAGMA table_info({table})")]
    if column not in columns:
        con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db():
    con = db()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fullname TEXT NOT NULL,
        username TEXT NOT NULL UNIQUE,
        email TEXT NOT NULL UNIQUE,
        password TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'student',
        status TEXT NOT NULL DEFAULT 'pending',
        photo TEXT,
        class_id INTEGER,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS classes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE
    );

    CREATE TABLE IF NOT EXISTS teachers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fullname TEXT NOT NULL,
        subject TEXT NOT NULL,
        email TEXT
    );

    CREATE TABLE IF NOT EXISTS grades (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        subject TEXT NOT NULL,
        score REAL NOT NULL,
        period TEXT NOT NULL,
        school_year TEXT NOT NULL,
        FOREIGN KEY(student_id) REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        content TEXT,
        photo TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        hidden INTEGER DEFAULT 0,
        FOREIGN KEY(user_id) REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS likes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        UNIQUE(post_id, user_id),
        FOREIGN KEY(post_id) REFERENCES posts(id) ON DELETE CASCADE,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS comments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        content TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(post_id) REFERENCES posts(id) ON DELETE CASCADE,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS announcements (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        content TEXT NOT NULL,
        photo TEXT,
        event_date TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # Compatible avec la base de données de l'ancienne version.
    add_column_if_missing(con, "posts", "media_type", "TEXT DEFAULT 'image'")

    con.commit()
    con.close()


# =========================================================
# ADMINISTRATOR
# =========================================================

def create_admin():
    con = db()
    admin_user = con.execute(
        "SELECT id FROM users WHERE email = ?", (ADMIN_EMAIL,)
    ).fetchone()

    if not admin_user:
        print("\n===================================")
        print(" CONFIGURATION DE L'ADMINISTRATION")
        print("===================================")
        password = getpass.getpass("Choisis le mot de passe administrateur : ")

        if len(password) < 14:
            print("Le mot de passe doit contenir au moins 14 caractères.")
            con.close()
            raise SystemExit

        confirmation = getpass.getpass("Confirme le mot de passe : ")
        if password != confirmation:
            print("Les mots de passe ne correspondent pas.")
            con.close()
            raise SystemExit

        con.execute("""
            INSERT INTO users
            (fullname, username, email, password, role, status)
            VALUES (?, ?, ?, ?, 'admin', 'active')
        """, (
            "Administrateur", "MylesAdmin", ADMIN_EMAIL,
            generate_password_hash(password)
        ))
        con.commit()
        print("Compte administrateur créé.")
    else:
        con.execute("""
            UPDATE users SET role='admin', status='active'
            WHERE email=?
        """, (ADMIN_EMAIL,))
        con.commit()

    con.close()


# =========================================================
# AUTHENTICATION AND ACCESS CONTROL
# =========================================================

def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None

    con = db()
    user = con.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    con.close()
    return user


def login_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user:
            return redirect(url_for("login"))

        if user["status"] == "banned":
            session.clear()
            flash("Ton compte a été suspendu par l'administration.")
            return redirect(url_for("login"))

        if user["status"] != "active":
            session.clear()
            flash("Ton compte attend encore l'approbation de l'administration.")
            return redirect(url_for("login"))

        return function(*args, **kwargs)
    return wrapper


def admin_required(function):
    @wraps(function)
    @login_required
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user or user["role"] != "admin":
            abort(403)
        return function(*args, **kwargs)
    return wrapper


def student_required(function):
    @wraps(function)
    @login_required
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user or user["role"] != "student":
            abort(403)
        return function(*args, **kwargs)
    return wrapper


# =========================================================
# MEDIA UPLOADS
# Photos et vidéos autorisées uniquement dans les publications
# des élèves. Pas de photo de profil à l'inscription.
# =========================================================

def save_student_media(file):
    if not file or not file.filename:
        return None, None

    filename = secure_filename(file.filename)
    if "." not in filename:
        raise ValueError("Fichier non reconnu.")

    extension = filename.rsplit(".", 1)[1].lower()
    if extension not in ALL_MEDIA_EXTENSIONS:
        raise ValueError("Format non autorisé. Utilise JPG, PNG, WEBP, MP4, WEBM ou MOV.")

    media_type = "video" if extension in VIDEO_EXTENSIONS else "image"
    new_name = secrets.token_hex(16) + "." + extension
    file.save(UPLOAD_DIR / new_name)
    return new_name, media_type


def remove_uploaded_file(filename):
    if not filename:
        return
    safe_name = Path(filename).name
    path = UPLOAD_DIR / safe_name
    if path.exists() and path.is_file():
        path.unlink()


# =========================================================
# SHARED DESIGN
# =========================================================

BASE = r"""
<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title }} | INSTITUT THE BEST COLLEGE</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
:root {
    --orange:#ed7d24; --red:#d94343; --dark:#242424;
    --grey:#747474; --light:#f3f4f6; --white:#fff;
    --line:#e5e7eb;
}
* { box-sizing:border-box; }
body {
    margin:0; padding-bottom:90px; background:var(--light);
    color:var(--dark); font-family:Inter,Arial,sans-serif;
}
a { color:inherit; }
.top-header {
    background:#fff; border-bottom:1px solid var(--line);
    padding:14px 5%; display:flex; align-items:center;
    justify-content:space-between; gap:12px;
}
.brand { color:var(--orange); font-size:15px; font-weight:800; }
.top-user { color:#777; font-size:12px; }
.container { width:94%; max-width:1050px; margin:22px auto; }
.card {
    background:#fff; padding:19px; border:1px solid var(--line);
    border-radius:13px; margin-bottom:16px;
}
h1 { font-size:24px; margin-top:0; }
h2 { font-size:19px; }
h3 { font-size:16px; }
p { line-height:1.55; }
.small { color:var(--grey); font-size:12px; }
input, textarea, select {
    width:100%; padding:12px; border:1px solid #d9dce1;
    border-radius:8px; margin:7px 0 14px; font:inherit;
    background:#fff; color:#222;
}
textarea { min-height:105px; resize:vertical; }
button, .btn {
    border:0; background:var(--orange); color:white;
    padding:11px 16px; border-radius:8px; cursor:pointer;
    font-weight:700; text-decoration:none; display:inline-block;
    font:inherit; font-size:13px;
}
button:hover, .btn:hover { filter:brightness(.96); }
.btn-grey { background:#555; }
.btn-red { background:#c0392b; }
.btn-light { background:#f0f1f3; color:#333; }
.flash {
    padding:12px; margin-bottom:12px; background:#fff0df;
    border-left:4px solid var(--orange); border-radius:6px;
}
.grid {
    display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr));
    gap:14px;
}
.stat { font-size:28px; font-weight:800; color:var(--orange); }
.table-wrap { overflow-x:auto; }
table { border-collapse:collapse; width:100%; min-width:650px; background:#fff; }
th,td { border:1px solid var(--line); padding:11px; text-align:left; font-size:13px; }
th { background:#f1f2f4; }
.avatar {
    width:42px; height:42px; border-radius:50%; object-fit:cover;
    background:#eee; display:inline-flex; align-items:center; justify-content:center;
}
.post-head { display:flex; align-items:center; gap:10px; }
.post-media {
    display:block; width:100%; max-height:520px; object-fit:contain;
    margin-top:12px; border-radius:10px; background:#111;
}
.post-actions { display:flex; flex-wrap:wrap; gap:8px; margin-top:12px; }
.post-actions form { margin:0; }
.post-actions button { background:#f0f1f3; color:#333; }
.comment { background:#f3f4f6; border-radius:9px; padding:10px; margin-top:8px; font-size:13px; }
.admin-actions { display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:10px; }
.admin-actions .btn, .admin-actions button {
    width:100%; min-height:44px; display:flex; align-items:center;
    justify-content:center; text-align:center;
}
.password-wrap { position:relative; }
.password-wrap input { padding-right:82px; }
.password-toggle {
    position:absolute; right:7px; top:14px; padding:7px 9px;
    background:#eee; color:#333; font-size:11px;
}
.auth-bg {
    min-height:calc(100vh - 150px); padding:22px 0;
    background:linear-gradient(135deg,#666 0%,#d94343 52%,#f28a2e 100%);
    border-radius:16px; display:flex; align-items:center; justify-content:center;
}
.auth-card {
    width:100%; max-width:470px; margin:0 12px; background:#fff;
    padding:25px; border-radius:16px; border:1px solid rgba(255,255,255,.4);
}
.bottom-nav {
    position:fixed; z-index:50; left:0; right:0; bottom:0;
    background:rgba(255,255,255,.98); border-top:1px solid #ddd;
    display:flex; justify-content:space-around; align-items:center;
    padding:8px 3px calc(8px + env(safe-area-inset-bottom));
}
.bottom-nav a {
    min-width:0; flex:1; display:flex; flex-direction:column;
    align-items:center; gap:4px; color:#666; text-decoration:none;
    font-size:10px; font-weight:600; padding:5px 1px;
}
.bottom-nav a.active { color:var(--orange); }
.nav-icon { font-size:17px; line-height:1; }
footer { text-align:center; color:#888; padding:20px; font-size:11px; }
@media(max-width:600px) {
    body { padding-bottom:84px; }
    .top-header { padding:12px 4%; }
    .container { margin:14px auto; }
    .card { padding:14px; }
    h1 { font-size:21px; }
    .auth-card { padding:19px; }
}
</style>
</head>
<body>
<header class="top-header">
    <div class="brand">INSTITUT THE BEST COLLEGE</div>
    {% if user %}
      <div class="top-user">{{ user.fullname }}</div>
    {% endif %}
</header>

<main class="container">
    {% for message in get_flashed_messages() %}
        <div class="flash">{{ message }}</div>
    {% endfor %}
    {{ content }}
</main>

{% if user %}
<nav class="bottom-nav">
    {% if user.role == 'admin' %}
        <a href="{{ url_for('admin') }}" class="{{ 'active' if active_nav == 'admin' else '' }}"><span class="nav-icon">⌂</span>Accueil</a>
        <a href="{{ url_for('students') }}" class="{{ 'active' if active_nav == 'students' else '' }}"><span class="nav-icon">▤</span>Élèves</a>
        <a href="{{ url_for('publications') }}" class="{{ 'active' if active_nav == 'announcements' else '' }}"><span class="nav-icon">▣</span>Annonces</a>
        <a href="{{ url_for('admin_posts') }}" class="{{ 'active' if active_nav == 'moderation' else '' }}"><span class="nav-icon">◉</span>Modération</a>
        <a href="{{ url_for('logout') }}"><span class="nav-icon">⋯</span>Quitter</a>
    {% else %}
        <a href="{{ url_for('home') }}"><span class="nav-icon">⌂</span>Accueil</a>
        <a href="{{ url_for('feed') }}" class="{{ 'active' if active_nav == 'feed' else '' }}"><span class="nav-icon">▤</span>Communauté</a>
        <a href="{{ url_for('student') }}" class="{{ 'active' if active_nav == 'student' else '' }}"><span class="nav-icon">◉</span>Profil</a>
        <a href="{{ url_for('student') }}#grades"><span class="nav-icon">▦</span>Notes</a>
        <a href="{{ url_for('logout') }}"><span class="nav-icon">⋯</span>Menu</a>
    {% endif %}
</nav>
{% endif %}

<footer>© 2026 INSTITUT THE BEST COLLEGE. Tous droits réservés.</footer>

<script>
function togglePassword(inputId, button) {
    const field = document.getElementById(inputId);
    if (!field) return;
    const visible = field.type === "password";
    field.type = visible ? "text" : "password";
    button.textContent = visible ? "Masquer" : "Voir";
}
</script>
</body>
</html>
"""


def page(title, template, active_nav="", **context):
    user = current_user()
    html = render_template_string(template, user=user, **context)
    return render_template_string(
        BASE, title=title, content=Markup(html),
        user=user, active_nav=active_nav
    )


# =========================================================
# PUBLIC HOMEPAGE
# =========================================================

@app.route("/")
def home():
    con = db()
    announcements = con.execute("""
        SELECT id,title,content,event_date,created_at
        FROM announcements ORDER BY id DESC LIMIT 10
    """).fetchall()
    con.close()

    return page("Accueil", """
    <div class="card">
        <h1>Bienvenue à INSTITUT THE BEST COLLEGE</h1>
        <p>La plateforme numérique de notre établissement : informations,
        espace élève et communauté scolaire.</p>
        {% if not user %}
          <a class="btn" href="{{ url_for('register') }}">Créer un compte élève</a>
          <a class="btn btn-grey" href="{{ url_for('login') }}">Se connecter</a>
        {% elif user.role == 'student' and user.status == 'active' %}
          <a class="btn" href="{{ url_for('feed') }}">Accéder à la communauté</a>
        {% elif user.role == 'admin' %}
          <a class="btn" href="{{ url_for('admin') }}">Administration</a>
        {% endif %}
    </div>

    <h2>Actualités de l'établissement</h2>
    {% for a in announcements %}
      <div class="card">
        <h3>{{ a.title }}</h3>
        <p style="white-space:pre-wrap">{{ a.content }}</p>
        {% if a.event_date %}<p class="small">Date : {{ a.event_date }}</p>{% endif %}
        <p class="small">{{ a.created_at }}</p>
      </div>
    {% else %}
      <div class="card">Les actualités de l'établissement apparaîtront ici.</div>
    {% endfor %}
    """, announcements=announcements)


# =========================================================
# REGISTRATION - NO PHOTO UPLOAD
# =========================================================

@app.route("/register", methods=["GET", "POST"])
def register():
    con = db()
    classes_list = con.execute("SELECT * FROM classes ORDER BY name").fetchall()

    if request.method == "POST":
        fullname = request.form.get("fullname", "").strip()
        username = request.form.get("username", "").strip().lower()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        class_id = request.form.get("class_id", "")

        if not all([fullname, username, email, password, class_id]):
            flash("Remplis tous les champs.")
        elif len(password) < 10:
            flash("Le mot de passe doit contenir au moins 10 caractères.")
        else:
            try:
                selected_class = con.execute(
                    "SELECT id FROM classes WHERE id=?", (int(class_id),)
                ).fetchone()
                if not selected_class:
                    raise ValueError("Classe invalide.")

                con.execute("""
                    INSERT INTO users
                    (fullname,username,email,password,role,status,class_id)
                    VALUES (?,?,?,?,'student','pending',?)
                """, (
                    fullname, username, email,
                    generate_password_hash(password), int(class_id)
                ))
                con.commit()
                con.close()
                flash("Inscription envoyée. Attends l'approbation de l'administration.")
                return redirect(url_for("login"))
            except ValueError as error:
                flash(str(error))
            except sqlite3.IntegrityError:
                flash("Cet email ou ce nom d'utilisateur est déjà utilisé.")

    con.close()
    return page("Inscription", """
    <div class="auth-bg">
      <div class="auth-card">
        <h1>Créer un compte élève</h1>
        <p class="small">Rejoins la communauté de ton établissement.</p>
        <form method="POST">
          <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
          <label>Nom complet</label>
          <input name="fullname" maxlength="100" required>
          <label>Nom d'utilisateur</label>
          <input name="username" maxlength="40" required>
          <label>Adresse email</label>
          <input type="email" name="email" maxlength="150" required>
          <label>Classe</label>
          <select name="class_id" required>
            <option value="">Choisir une classe</option>
            {% for c in classes_list %}
              <option value="{{ c.id }}">{{ c.name }}</option>
            {% endfor %}
          </select>
          <label>Mot de passe</label>
          <div class="password-wrap">
            <input id="register-password" type="password" name="password" minlength="10" required>
            <button class="password-toggle" type="button" onclick="togglePassword('register-password',this)">Voir</button>
          </div>
          <button type="submit" style="width:100%">Envoyer mon inscription</button>
        </form>
        <p class="small">Déjà inscrit ? <a href="{{ url_for('login') }}">Se connecter</a></p>
      </div>
    </div>
    """, classes_list=classes_list)


# =========================================================
# LOGIN / LOGOUT
# =========================================================

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        con = db()
        user = con.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        con.close()

        if user and check_password_hash(user["password"], password):
            if user["status"] == "banned":
                flash("Ton compte a été suspendu.")
            elif user["status"] == "pending":
                flash("Ton inscription attend l'approbation de l'administration.")
            elif user["status"] == "active":
                session.clear()
                session["user_id"] = user["id"]
                session.permanent = True
                return redirect(url_for("admin" if user["role"] == "admin" else "feed"))
        else:
            flash("Email ou mot de passe incorrect.")

    return page("Connexion", """
    <div class="auth-bg">
      <div class="auth-card">
        <h1>Connexion</h1>
        <p class="small">Accède à ton espace personnel.</p>
        <form method="POST">
          <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
          <label>Email</label>
          <input type="email" name="email" required>
          <label>Mot de passe</label>
          <div class="password-wrap">
            <input id="login-password" type="password" name="password" required>
            <button class="password-toggle" type="button" onclick="togglePassword('login-password',this)">Voir</button>
          </div>
          <button style="width:100%">Se connecter</button>
        </form>
        <p class="small">Pas encore de compte ? <a href="{{ url_for('register') }}">S'inscrire</a></p>
      </div>
    </div>
    """)


@app.route("/logout")
def logout():
    session.clear()
    flash("Tu es déconnecté.")
    return redirect(url_for("home"))


# =========================================================
# ADMIN DASHBOARD
# =========================================================

@app.route("/admin")
@admin_required
def admin():
    con = db()
    total = con.execute("SELECT COUNT(*) FROM users WHERE role='student'").fetchone()[0]
    pending = con.execute("SELECT COUNT(*) FROM users WHERE role='student' AND status='pending'").fetchone()[0]
    banned = con.execute("SELECT COUNT(*) FROM users WHERE role='student' AND status='banned'").fetchone()[0]
    post_count = con.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
    con.close()

    return page("Administration", """
    <h1>Administration</h1>
    <p class="small">Espace privé de gestion de l'établissement.</p>
    <div class="grid">
      <div class="card"><div class="small">Élèves inscrits</div><div class="stat">{{ total }}</div></div>
      <div class="card"><div class="small">En attente</div><div class="stat">{{ pending }}</div></div>
      <div class="card"><div class="small">Comptes suspendus</div><div class="stat">{{ banned }}</div></div>
      <div class="card"><div class="small">Publications élèves</div><div class="stat">{{ post_count }}</div></div>
    </div>
    <div class="card">
      <h2>Outils d'administration</h2>
      <div class="admin-actions">
        <a class="btn" href="{{ url_for('students') }}">Liste des élèves</a>
        <a class="btn" href="{{ url_for('classes') }}">Gérer les classes</a>
        <a class="btn" href="{{ url_for('teachers') }}">Gérer les enseignants</a>
        <a class="btn" href="{{ url_for('admin_grades') }}">Gérer les notes</a>
        <a class="btn" href="{{ url_for('publications') }}">Annonces administratives</a>
        <a class="btn" href="{{ url_for('admin_posts') }}">Modérer les publications</a>
      </div>
    </div>
    """, active_nav="admin", total=total, pending=pending, banned=banned, post_count=post_count)


# =========================================================
# ADMIN: STUDENT REGISTER
# =========================================================

@app.route("/admin/students")
@admin_required
def students():
    con = db()
    rows = con.execute("""
        SELECT users.*, classes.name AS class_name
        FROM users LEFT JOIN classes ON users.class_id=classes.id
        WHERE users.role='student' ORDER BY users.id DESC
    """).fetchall()
    con.close()

    return page("Registre des élèves", """
    <div class="card">
      <h1>Registre des élèves</h1>
      <p class="small">Tableau privé visible uniquement par l'administration.</p>
      <div class="table-wrap">
      <table>
        <thead><tr><th>N°</th><th>Nom complet</th><th>Utilisateur</th><th>Email</th><th>Classe</th><th>Statut</th><th>Actions</th></tr></thead>
        <tbody>
        {% for s in rows %}
          <tr>
            <td>{{ s.id }}</td><td>{{ s.fullname }}</td><td>{{ s.username }}</td>
            <td>{{ s.email }}</td><td>{{ s.class_name or 'Non définie' }}</td><td>{{ s.status }}</td>
            <td>
              <div style="display:grid;gap:5px;min-width:110px">
              {% if s.status == 'pending' %}
                <form method="POST" action="{{ url_for('approve',user_id=s.id) }}">
                  <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                  <button style="width:100%">Approuver</button>
                </form>
              {% endif %}
              {% if s.status == 'banned' %}
                <form method="POST" action="{{ url_for('unban',user_id=s.id) }}">
                  <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                  <button style="width:100%">Réactiver</button>
                </form>
              {% elif s.status == 'active' %}
                <form method="POST" action="{{ url_for('ban',user_id=s.id) }}">
                  <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                  <button class="btn-red" style="width:100%">Suspendre</button>
                </form>
              {% endif %}
              </div>
            </td>
          </tr>
        {% else %}
          <tr><td colspan="7">Aucun élève inscrit.</td></tr>
        {% endfor %}
        </tbody>
      </table>
      </div>
    </div>
    """, active_nav="students", rows=rows)


@app.route("/admin/approve/<int:user_id>", methods=["POST"])
@admin_required
def approve(user_id):
    con = db()
    con.execute("UPDATE users SET status='active' WHERE id=? AND role='student' AND status='pending'", (user_id,))
    con.commit()
    con.close()
    flash("Inscription approuvée.")
    return redirect(url_for("students"))


@app.route("/admin/ban/<int:user_id>", methods=["POST"])
@admin_required
def ban(user_id):
    con = db()
    con.execute("UPDATE users SET status='banned' WHERE id=? AND role='student'", (user_id,))
    con.commit()
    con.close()
    flash("Compte de l'élève suspendu.")
    return redirect(url_for("students"))


@app.route("/admin/unban/<int:user_id>", methods=["POST"])
@admin_required
def unban(user_id):
    con = db()
    con.execute("UPDATE users SET status='active' WHERE id=? AND role='student' AND status='banned'", (user_id,))
    con.commit()
    con.close()
    flash("Compte réactivé.")
    return redirect(url_for("students"))


# =========================================================
# ADMIN: CLASSES
# =========================================================

@app.route("/admin/classes", methods=["GET", "POST"])
@admin_required
def classes():
    con = db()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if name:
            try:
                con.execute("INSERT INTO classes(name) VALUES(?)", (name,))
                con.commit()
                flash("Classe ajoutée.")
            except sqlite3.IntegrityError:
                flash("Cette classe existe déjà.")
    rows = con.execute("SELECT * FROM classes ORDER BY name").fetchall()
    con.close()

    return page("Classes", """
    <div class="card">
      <h1>Gestion des classes</h1>
      <form method="POST">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <input name="name" maxlength="60" placeholder="Exemple : 3e A" required>
        <button>Ajouter la classe</button>
      </form>
    </div>
    <div class="card"><h2>Classes existantes</h2>
      {% for c in rows %}<p>{{ c.name }}</p>{% else %}<p>Aucune classe.</p>{% endfor %}
    </div>
    """, rows=rows)


# =========================================================
# ADMIN: TEACHERS
# =========================================================

@app.route("/admin/teachers", methods=["GET", "POST"])
@admin_required
def teachers():
    con = db()
    if request.method == "POST":
        fullname = request.form.get("fullname", "").strip()
        subject = request.form.get("subject", "").strip()
        email = request.form.get("email", "").strip()
        if fullname and subject:
            con.execute("INSERT INTO teachers(fullname,subject,email) VALUES(?,?,?)", (fullname, subject, email))
            con.commit()
            flash("Enseignant ajouté.")
    rows = con.execute("SELECT * FROM teachers ORDER BY fullname").fetchall()
    con.close()

    return page("Enseignants", """
    <div class="card">
      <h1>Gestion des enseignants</h1>
      <form method="POST">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <input name="fullname" placeholder="Nom complet" required>
        <input name="subject" placeholder="Matière enseignée" required>
        <input type="email" name="email" placeholder="Email facultatif">
        <button>Ajouter</button>
      </form>
    </div>
    <div class="card"><h2>Liste des enseignants</h2>
      {% for t in rows %}<p><b>{{ t.fullname }}</b> — {{ t.subject }} — {{ t.email or '' }}</p>
      {% else %}<p>Aucun enseignant.</p>{% endfor %}
    </div>
    """, rows=rows)


# =========================================================
# ADMIN: GRADES
# =========================================================

@app.route("/admin/grades", methods=["GET", "POST"])
@admin_required
def admin_grades():
    con = db()
    if request.method == "POST":
        student_id = request.form.get("student_id", "")
        subject = request.form.get("subject", "").strip()
        score = request.form.get("score", "")
        period = request.form.get("period", "")
        year = request.form.get("year", "").strip()
        try:
            score_value = float(score)
            student_record = con.execute(
                "SELECT id FROM users WHERE id=? AND role='student' AND status='active'",
                (student_id,)
            ).fetchone()
            if not student_record or not subject or not year or not 0 <= score_value <= 20:
                raise ValueError
            if period not in ("T1", "T2", "T3"):
                raise ValueError
            con.execute("""
                INSERT INTO grades(student_id,subject,score,period,school_year)
                VALUES(?,?,?,?,?)
            """, (student_id, subject, score_value, period, year))
            con.commit()
            flash("Note enregistrée.")
        except (ValueError, TypeError):
            flash("Vérifie les informations et la note sur 20.")

    students_list = con.execute("""
        SELECT id,fullname FROM users
        WHERE role='student' AND status='active' ORDER BY fullname
    """).fetchall()
    grades = con.execute("""
        SELECT grades.*,users.fullname FROM grades
        JOIN users ON grades.student_id=users.id
        ORDER BY grades.id DESC LIMIT 100
    """).fetchall()
    con.close()

    return page("Notes", """
    <div class="card">
      <h1>Gestion des notes</h1>
      <form method="POST">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Élève</label>
        <select name="student_id" required>
          {% for s in students_list %}<option value="{{ s.id }}">{{ s.fullname }}</option>{% endfor %}
        </select>
        <input name="subject" placeholder="Matière" required>
        <input type="number" name="score" min="0" max="20" step="0.01" placeholder="Note sur 20" required>
        <select name="period"><option value="T1">Trimestre 1</option><option value="T2">Trimestre 2</option><option value="T3">Trimestre 3</option></select>
        <input name="year" placeholder="Année scolaire : 2026-2027" required>
        <button>Enregistrer la note</button>
      </form>
    </div>
    <div class="card">
      <h2>Notes enregistrées</h2>
      <div class="table-wrap"><table>
        <tr><th>Élève</th><th>Matière</th><th>Note</th><th>Période</th><th>Année</th></tr>
        {% for g in grades %}<tr><td>{{ g.fullname }}</td><td>{{ g.subject }}</td><td>{{ g.score }}/20</td><td>{{ g.period }}</td><td>{{ g.school_year }}</td></tr>{% endfor %}
      </table></div>
    </div>
    """, students_list=students_list, grades=grades)


# =========================================================
# STUDENT PROFILE
# =========================================================

@app.route("/student")
@student_required
def student():
    user = current_user()
    con = db()
    grades = con.execute(
        "SELECT * FROM grades WHERE student_id=? ORDER BY id DESC",
        (user["id"],)
    ).fetchall()
    class_row = con.execute("SELECT name FROM classes WHERE id=?", (user["class_id"],)).fetchone() if user["class_id"] else None
    con.close()

    return page("Mon espace", """
    <div class="card">
      <h1>Mon espace élève</h1>
      <h2>{{ user.fullname }}</h2>
      <p>Nom utilisateur : @{{ user.username }}</p>
      <p>Email : {{ user.email }}</p>
      <p>Classe : {{ class_name or 'Non définie' }}</p>
      <p>Statut : {{ user.status }}</p>
      <a class="btn" href="{{ url_for('feed') }}">Voir la communauté</a>
    </div>
    <div class="card" id="grades">
      <h2>Mes notes</h2>
      <div class="table-wrap"><table>
        <tr><th>Matière</th><th>Note</th><th>Trimestre</th><th>Année</th></tr>
        {% for g in grades %}
          <tr><td>{{ g.subject }}</td><td>{{ g.score }}/20</td><td>{{ g.period }}</td><td>{{ g.school_year }}</td></tr>
        {% else %}
          <tr><td colspan="4">Aucune note disponible.</td></tr>
        {% endfor %}
      </table></div>
    </div>
    """, active_nav="student", grades=grades, class_name=class_row["name"] if class_row else None)


# =========================================================
# STUDENT SOCIAL FEED: TEXT, IMAGE AND VIDEO
# =========================================================

@app.route("/feed")
@student_required
def feed():
    user = current_user()
    con = db()
    posts = con.execute("""
        SELECT posts.*,users.fullname,users.username,
          (SELECT COUNT(*) FROM likes WHERE likes.post_id=posts.id) AS like_count,
          (SELECT COUNT(*) FROM comments WHERE comments.post_id=posts.id) AS comment_count,
          EXISTS(SELECT 1 FROM likes WHERE likes.post_id=posts.id AND likes.user_id=?) AS liked
        FROM posts JOIN users ON posts.user_id=users.id
        WHERE posts.hidden=0 AND users.status='active'
        ORDER BY posts.id DESC LIMIT 100
    """, (user["id"],)).fetchall()

    comments = {}
    for post in posts:
        comments[post["id"]] = con.execute("""
            SELECT comments.*,users.fullname FROM comments
            JOIN users ON comments.user_id=users.id
            WHERE comments.post_id=? ORDER BY comments.id ASC LIMIT 30
        """, (post["id"],)).fetchall()
    con.close()

    return page("Communauté", """
    <div class="card">
      <h1>Communauté des élèves</h1>
      <p class="small">Partage tes idées, tes textes, tes photos et tes vidéos avec les élèves de ton établissement.</p>
    </div>

    <div class="card">
      <h2>Créer une publication</h2>
      <form method="POST" action="{{ url_for('create_post') }}" enctype="multipart/form-data">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <textarea name="content" maxlength="3000" placeholder="À quoi penses-tu ?"></textarea>
        <label>Ajouter une photo ou une vidéo (facultatif)</label>
        <input type="file" name="media" accept="image/jpeg,image/png,image/webp,video/mp4,video/webm,video/quicktime">
        <p class="small">Images : JPG, PNG, WEBP. Vidéos : MP4, WEBM, MOV. Maximum 25 Mo.</p>
        <button>Publier</button>
      </form>
    </div>

    {% for p in posts %}
      <div class="card">
        <div class="post-head">
          <div class="avatar">{{ p.fullname[:1]|upper }}</div>
          <div><b>{{ p.fullname }}</b><br><span class="small">@{{ p.username }} · {{ p.created_at }}</span></div>
        </div>
        {% if p.content %}<p style="white-space:pre-wrap">{{ p.content }}</p>{% endif %}
        {% if p.photo %}
          {% if p.media_type == 'video' %}
            <video class="post-media" controls preload="metadata">
              <source src="{{ url_for('static',filename='uploads/'+p.photo) }}">
              Ton navigateur ne peut pas lire cette vidéo.
            </video>
          {% else %}
            <img class="post-media" src="{{ url_for('static',filename='uploads/'+p.photo) }}" alt="Photo publiée">
          {% endif %}
        {% endif %}
        <p class="small">{{ p.like_count }} J'aime · {{ p.comment_count }} commentaires</p>
        <div class="post-actions">
          <form method="POST" action="{{ url_for('like_post',post_id=p.id) }}">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
            <button>{{ 'Aimé' if p.liked else 'J’aime' }}</button>
          </form>
          {% if p.user_id == user.id %}
          <form method="POST" action="{{ url_for('delete_post',post_id=p.id) }}" onsubmit="return confirm('Supprimer cette publication ?')">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
            <button class="btn-red">Supprimer</button>
          </form>
          {% endif %}
        </div>
        {% for c in comments[p.id] %}
          <div class="comment"><b>{{ c.fullname }}</b> : {{ c.content }}</div>
        {% endfor %}
        <form method="POST" action="{{ url_for('comment_post',post_id=p.id) }}">
          <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
          <input name="content" maxlength="1000" placeholder="Écrire un commentaire..." required>
          <button>Commenter</button>
        </form>
      </div>
    {% else %}
      <div class="card">Aucune publication pour le moment. Tu peux commencer la conversation.</div>
    {% endfor %}
    """, active_nav="feed", posts=posts, comments=comments)


@app.route("/post/create", methods=["POST"])
@student_required
def create_post():
    user = current_user()
    content = request.form.get("content", "").strip()
    media_name = None
    media_type = None

    try:
        media_name, media_type = save_student_media(request.files.get("media"))
        if not content and not media_name:
            flash("Écris un texte ou ajoute une photo/vidéo.")
            return redirect(url_for("feed"))

        con = db()
        con.execute("""
            INSERT INTO posts(user_id,content,photo,media_type)
            VALUES(?,?,?,?)
        """, (user["id"], content, media_name, media_type))
        con.commit()
        con.close()
        flash("Publication publiée.")
    except ValueError as error:
        flash(str(error))
        if media_name:
            remove_uploaded_file(media_name)

    return redirect(url_for("feed"))


@app.route("/post/like/<int:post_id>", methods=["POST"])
@student_required
def like_post(post_id):
    user = current_user()
    con = db()
    post = con.execute("SELECT id FROM posts WHERE id=? AND hidden=0", (post_id,)).fetchone()
    if post:
        existing = con.execute(
            "SELECT id FROM likes WHERE post_id=? AND user_id=?",
            (post_id, user["id"])
        ).fetchone()
        if existing:
            con.execute("DELETE FROM likes WHERE id=?", (existing["id"],))
        else:
            con.execute("INSERT INTO likes(post_id,user_id) VALUES(?,?)", (post_id, user["id"]))
    con.commit()
    con.close()
    return redirect(url_for("feed"))


@app.route("/post/comment/<int:post_id>", methods=["POST"])
@student_required
def comment_post(post_id):
    user = current_user()
    content = request.form.get("content", "").strip()[:1000]
    if content:
        con = db()
        post = con.execute("SELECT id FROM posts WHERE id=? AND hidden=0", (post_id,)).fetchone()
        if post:
            con.execute(
                "INSERT INTO comments(post_id,user_id,content) VALUES(?,?,?)",
                (post_id, user["id"], content)
            )
            con.commit()
        con.close()
    return redirect(url_for("feed"))


@app.route("/post/delete/<int:post_id>", methods=["POST"])
@student_required
def delete_post(post_id):
    user = current_user()
    con = db()
    post = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
    if post and post["user_id"] == user["id"]:
        con.execute("DELETE FROM posts WHERE id=?", (post_id,))
        con.commit()
        remove_uploaded_file(post["photo"])
    con.close()
    return redirect(url_for("feed"))


# =========================================================
# ADMIN MODERATION OF STUDENT POSTS
# =========================================================

@app.route("/admin/posts")
@admin_required
def admin_posts():
    con = db()
    posts = con.execute("""
        SELECT posts.*,users.fullname FROM posts
        JOIN users ON posts.user_id=users.id ORDER BY posts.id DESC
    """).fetchall()
    con.close()

    return page("Modération", """
    <div class="card">
      <h1>Modération des publications</h1>
      {% for p in posts %}
        <div class="card">
          <b>{{ p.fullname }}</b>
          <p style="white-space:pre-wrap">{{ p.content }}</p>
          {% if p.photo %}
            {% if p.media_type == 'video' %}
              <video class="post-media" controls preload="metadata"><source src="{{ url_for('static',filename='uploads/'+p.photo) }}"></video>
            {% else %}
              <img class="post-media" src="{{ url_for('static',filename='uploads/'+p.photo) }}" alt="Photo publiée">
            {% endif %}
          {% endif %}
          <p class="small">Statut : {{ 'Masquée' if p.hidden else 'Visible' }}</p>
          <form method="POST" action="{{ url_for('moderate_post',post_id=p.id) }}">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
            {% if p.hidden %}<button>Rendre visible</button>{% else %}<button class="btn-red">Masquer</button>{% endif %}
          </form>
          <form method="POST" action="{{ url_for('admin_delete_post',post_id=p.id) }}" onsubmit="return confirm('Supprimer définitivement cette publication ?')">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
            <button class="btn-grey" style="margin-top:7px">Supprimer définitivement</button>
          </form>
        </div>
      {% else %}<p>Aucune publication.</p>{% endfor %}
    </div>
    """, active_nav="moderation", posts=posts)


@app.route("/admin/posts/<int:post_id>/moderate", methods=["POST"])
@admin_required
def moderate_post(post_id):
    con = db()
    con.execute(
        "UPDATE posts SET hidden=CASE WHEN hidden=0 THEN 1 ELSE 0 END WHERE id=?",
        (post_id,)
    )
    con.commit()
    con.close()
    flash("Publication modifiée.")
    return redirect(url_for("admin_posts"))


@app.route("/admin/posts/<int:post_id>/delete", methods=["POST"])
@admin_required
def admin_delete_post(post_id):
    con = db()
    post = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
    if post:
        con.execute("DELETE FROM posts WHERE id=?", (post_id,))
        con.commit()
        remove_uploaded_file(post["photo"])
    con.close()
    flash("Publication supprimée.")
    return redirect(url_for("admin_posts"))


# =========================================================
# ADMIN ANNOUNCEMENTS: TEXT ONLY + DELETE BUTTON
# =========================================================

@app.route("/admin/publications", methods=["GET", "POST"])
@admin_required
def publications():
    con = db()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        content = request.form.get("content", "").strip()
        event_date = request.form.get("event_date", "").strip()
        if title and content:
            con.execute("""
                INSERT INTO announcements(title,content,event_date)
                VALUES(?,?,?)
            """, (title, content, event_date))
            con.commit()
            flash("Annonce administrative publiée.")
        else:
            flash("Ajoute un titre et un texte.")

    rows = con.execute("SELECT * FROM announcements ORDER BY id DESC").fetchall()
    con.close()

    return page("Annonces administratives", """
    <div class="card">
      <h1>Publier une annonce administrative</h1>
      <p class="small">Cette section accepte uniquement du texte : aucun import de photo ou vidéo.</p>
      <form method="POST">
        <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
        <label>Titre</label>
        <input name="title" maxlength="150" placeholder="Titre de l'annonce" required>
        <label>Message</label>
        <textarea name="content" maxlength="5000" placeholder="Écris une information pour les élèves..." required></textarea>
        <label>Date de l'événement (facultatif)</label>
        <input type="date" name="event_date">
        <button>Publier l'annonce</button>
      </form>
    </div>

    <div class="card">
      <h2>Annonces publiées</h2>
      {% for a in rows %}
        <div class="card">
          <h3>{{ a.title }}</h3>
          <p style="white-space:pre-wrap">{{ a.content }}</p>
          {% if a.event_date %}<p class="small">Date : {{ a.event_date }}</p>{% endif %}
          <p class="small">Publié le {{ a.created_at }}</p>
          <form method="POST" action="{{ url_for('delete_announcement',announcement_id=a.id) }}" onsubmit="return confirm('Supprimer cette annonce administrative ?')">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
            <button class="btn-red">Supprimer cette publication</button>
          </form>
        </div>
      {% else %}<p>Aucune annonce publiée.</p>{% endfor %}
    </div>
    """, active_nav="announcements", rows=rows)


@app.route("/admin/publications/<int:announcement_id>/delete", methods=["POST"])
@admin_required
def delete_announcement(announcement_id):
    con = db()
    con.execute("DELETE FROM announcements WHERE id=?", (announcement_id,))
    con.commit()
    con.close()
    flash("Annonce administrative supprimée.")
    return redirect(url_for("publications"))


# =========================================================
# ERROR PAGES
# =========================================================

@app.errorhandler(403)
def forbidden(error):
    return page("Accès refusé", """
    <div class="card">
      <h1>Accès refusé</h1>
      <p>Tu n'as pas l'autorisation d'accéder à cette page.</p>
      <a class="btn" href="{{ url_for('home') }}">Retour</a>
    </div>
    """), 403


@app.errorhandler(404)
def not_found(error):
    return page("Page introuvable", """
    <div class="card">
      <h1>Page introuvable</h1>
      <a class="btn" href="{{ url_for('home') }}">Retour à l'accueil</a>
    </div>
    """), 404


@app.errorhandler(413)
def too_large(error):
    return page("Fichier trop volumineux", """
    <div class="card">
      <h1>Fichier trop volumineux</h1>
      <p>La taille maximale autorisée est de 25 Mo.</p>
      <a class="btn" href="{{ url_for('home') }}">Retour</a>
    </div>
    """), 413


# =========================================================
# START
# =========================================================

if __name__ == "__main__":
    init_db()
    create_admin()

    print("\n====================================")
    print(" INSTITUT THE BEST COLLEGE")
    print("====================================")
    print("Adresse locale : http://127.0.0.1:5500")
    print("Administration :", ADMIN_EMAIL)
    print("====================================\n")

    # debug=False pour éviter le mode débogage en accès réseau.
    app.run(host="0.0.0.0", port=5500, debug=False)
