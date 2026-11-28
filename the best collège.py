import os
import sqlite3
import secrets
from pathlib import Path
from functools import wraps
from datetime import datetime

from markupsafe import Markup
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

from flask import (
    Flask, request, redirect, url_for,
    session, render_template_string, flash, abort
)
from flask_wtf.csrf import CSRFProtect

try:
    from PIL import Image
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False


# =====================================================
# CONFIGURATION
# =====================================================

APP_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = APP_DIR / "static" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = APP_DIR / "school.db"
SECRET_FILE = APP_DIR / ".secret_key"

if os.environ.get("FLASK_SECRET_KEY"):
    SECRET_KEY = os.environ["FLASK_SECRET_KEY"]
else:
    if not SECRET_FILE.exists():
        SECRET_FILE.write_text(secrets.token_hex(32))
    SECRET_KEY = SECRET_FILE.read_text().strip()

app = Flask(__name__)
app.secret_key = SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["PERMANENT_SESSION_LIFETIME"] = 28800

csrf = CSRFProtect(app)

SCHOOL_NAME = "INSTITUT THE BEST COLLEGE"
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "myleszeng5@gmail.com")

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}

# Pagination du feed
FEED_PER_PAGE = 20


# =====================================================
# DATABASE
# =====================================================

def db():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _migrate_columns(con):
    """Ajoute les colonnes manquantes sur une base existante."""
    migrations = {
        "posts": {
            "hidden": "ALTER TABLE posts ADD COLUMN hidden INTEGER DEFAULT 0",
        },
        "users": {
            "photo": "ALTER TABLE users ADD COLUMN photo TEXT",
            "class_id": "ALTER TABLE users ADD COLUMN class_id INTEGER",
        },
        "announcements": {
            "photo": "ALTER TABLE announcements ADD COLUMN photo TEXT",
            "event_date": "ALTER TABLE announcements ADD COLUMN event_date TEXT",
        },
    }
    for table, columns in migrations.items():
        existing = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        for column, sql in columns.items():
            if column not in existing:
                con.execute(sql)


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

    _migrate_columns(con)

    con.commit()
    con.close()


# Initialisation au chargement du module (fonctionne aussi sous gunicorn/flask run)
init_db()


# =====================================================
# FIRST ADMINISTRATOR
# =====================================================

def create_admin():
    """
    Crée / réactive le compte administrateur.
    Le mot de passe doit être fourni via ADMIN_PASSWORD.
    Si aucun admin n'existe et ADMIN_PASSWORD est absent, on saute silencieusement
    (au lieu de bloquer avec getpass sous gunicorn).
    """
    con = db()

    admin = con.execute(
        "SELECT id FROM users WHERE email = ?",
        (ADMIN_EMAIL,)
    ).fetchone()

    if admin:
        con.execute("""
            UPDATE users
            SET role = 'admin', status = 'active'
            WHERE email = ?
        """, (ADMIN_EMAIL,))
        con.commit()
        con.close()
        return

    password = os.environ.get("ADMIN_PASSWORD")

    if not password:
        con.close()
        print(
            "\n[ADMIN] Aucun administrateur existant. "
            "Définis ADMIN_PASSWORD pour créer le compte admin.\n"
        )
        return

    if len(password) < 14:
        con.close()
        print("[ADMIN] ADMIN_PASSWORD doit contenir au moins 14 caractères. Compte non créé.")
        return

    con.execute("""
        INSERT INTO users
        (fullname, username, email, password, role, status)
        VALUES (?, ?, ?, ?, 'admin', 'active')
    """, (
        "Administrateur",
        "MylesAdmin",
        ADMIN_EMAIL,
        generate_password_hash(password)
    ))

    con.commit()
    con.close()
    print("[ADMIN] Compte administrateur créé.")


# =====================================================
# AUTHENTICATION
# =====================================================

def current_user():
    if "user_id" not in session:
        return None

    con = db()
    user = con.execute(
        "SELECT * FROM users WHERE id = ?",
        (session["user_id"],)
    ).fetchone()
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
            flash("Ton compte est en attente d'approbation.")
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


# =====================================================
# PHOTO UPLOAD
# =====================================================

def save_image(file):
    if not file or not file.filename:
        return None

    filename = secure_filename(file.filename)

    if "." not in filename:
        return None

    extension = filename.rsplit(".", 1)[1].lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise ValueError("Format photo non autorisé.")

    # Validation du contenu réel (magic bytes via Pillow)
    if PIL_AVAILABLE:
        try:
            file.stream.seek(0)
            img = Image.open(file.stream)
            img.verify()
            file.stream.seek(0)
        except Exception:
            raise ValueError("Le fichier n'est pas une image valide.")

    new_name = secrets.token_hex(16) + "." + extension
    file.save(UPLOAD_DIR / new_name)

    return new_name


# =====================================================
# HTML DESIGN
# =====================================================

BASE = """
<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title }} | INSTITUT THE BEST COLLEGE</title>

<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">

<style>
:root {
    --orange: #ed7d24;
    --dark: #242424;
    --grey: #747474;
    --light: #f4f5f7;
    --white: #fff;
}

* { box-sizing: border-box; }

body {
    margin: 0;
    background: var(--light);
    font-family: Inter, Arial, sans-serif;
    color: var(--dark);
}

header {
    background: white;
    border-bottom: 1px solid #e5e5e5;
    padding: 15px 5%;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
}

.brand {
    font-weight: 800;
    color: var(--orange);
    font-size: 17px;
}

nav {
    display: flex;
    gap: 15px;
    flex-wrap: wrap;
}

nav a {
    color: #444;
    text-decoration: none;
    font-size: 13px;
    font-weight: 600;
}

nav a:hover { color: var(--orange); }

.container {
    width: 94%;
    max-width: 1100px;
    margin: 25px auto;
}

.card {
    background: white;
    padding: 20px;
    border: 1px solid #e6e6e6;
    border-radius: 12px;
    margin-bottom: 18px;
}

h1 { font-size: 25px; }
h2 { font-size: 19px; }
h3 { font-size: 16px; }

input, textarea, select {
    width: 100%;
    padding: 12px;
    border: 1px solid #ddd;
    border-radius: 7px;
    margin: 7px 0 15px;
    font-family: inherit;
}

textarea { min-height: 100px; resize: vertical; }

button, .btn {
    border: 0;
    background: var(--orange);
    color: white;
    padding: 11px 17px;
    border-radius: 7px;
    cursor: pointer;
    font-weight: 600;
    text-decoration: none;
    display: inline-block;
    text-align: center;
    transition: opacity .2s ease;
}

button:hover, .btn:hover { opacity: .9; }
button:disabled { opacity: .7; cursor: wait; }

.btn-grey { background: #555; }
.btn-red { background: #c0392b; }

body.admin-area button,
body.admin-area .btn {
    width: 220px;
    max-width: 100%;
    min-height: 42px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    text-align: center;
}

body.admin-area form { margin-bottom: 10px; }

.small { color: var(--grey); font-size: 12px; }

.flash {
    padding: 12px;
    margin-bottom: 12px;
    background: #fff0df;
    border-left: 4px solid var(--orange);
    border-radius: 5px;
}

table {
    border-collapse: collapse;
    width: 100%;
    min-width: 650px;
    background: white;
}

th, td {
    border: 1px solid #e6e6e6;
    padding: 11px;
    text-align: left;
    font-size: 13px;
}

th { background: #f1f1f1; }
.table-wrap { overflow-x: auto; }

.avatar {
    width: 42px;
    height: 42px;
    border-radius: 50%;
    object-fit: cover;
    background: #eee;
}

.post-photo {
    width: 100%;
    max-height: 500px;
    object-fit: contain;
    margin-top: 10px;
    border-radius: 8px;
    background: #f3f3f3;
}

.post-head { display: flex; align-items: center; gap: 10px; }
.post-actions { display: flex; gap: 12px; margin-top: 12px; flex-wrap: wrap; }
.post-actions form { margin: 0; }
.post-actions button { background: #f1f1f1; color: #333; }

.comment {
    background: #f4f5f7;
    border-radius: 8px;
    padding: 9px;
    margin-top: 8px;
    font-size: 13px;
}

.grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
    gap: 15px;
}

.stat { font-size: 28px; font-weight: 800; color: var(--orange); }

footer {
    text-align: center;
    color: #888;
    padding: 25px;
    font-size: 12px;
}

.pagination {
    display: flex;
    gap: 10px;
    justify-content: center;
    margin: 20px 0;
    flex-wrap: wrap;
}

.pagination a, .pagination span {
    padding: 8px 14px;
    background: white;
    border: 1px solid #e6e6e6;
    border-radius: 6px;
    text-decoration: none;
    color: var(--dark);
    font-size: 13px;
    font-weight: 600;
}

.pagination .current {
    background: var(--orange);
    color: white;
    border-color: var(--orange);
}

#loading-screen {
    position: fixed;
    inset: 0;
    z-index: 99999;
    background: white;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    opacity: 1;
    visibility: visible;
    transition: opacity .35s ease, visibility .35s ease;
}

#loading-screen.hide {
    opacity: 0;
    visibility: hidden;
    pointer-events: none;
}

.loader {
    width: 48px;
    height: 48px;
    border: 4px solid #f0e5dc;
    border-top-color: var(--orange);
    border-radius: 50%;
    animation: spin .8s linear infinite;
}

.loading-title {
    margin-top: 20px;
    font-weight: 800;
    color: var(--dark);
    font-size: 15px;
    text-align: center;
}

.loading-subtitle {
    margin-top: 8px;
    color: var(--grey);
    font-size: 12px;
}

.btn-loader {
    display: inline-block;
    width: 15px;
    height: 15px;
    border: 2px solid rgba(255,255,255,.4);
    border-top-color: white;
    border-radius: 50%;
    margin-right: 8px;
    animation: spin .7s linear infinite;
    flex-shrink: 0;
}

@keyframes spin { to { transform: rotate(360deg); } }

@media(max-width:600px) {
    header { padding: 14px; }
    nav { gap: 10px; }
    h1 { font-size: 21px; }
    .container { margin-top: 15px; }
    .card { padding: 14px; }
    body.admin-area button,
    body.admin-area .btn { width: 100%; }
}
</style>
</head>

<body class="{{ 'admin-area' if user and user.role == 'admin' else '' }}">

<div id="loading-screen" role="status" aria-live="polite">
    <div class="loader"></div>
    <div class="loading-title">INSTITUT THE BEST COLLEGE</div>
    <div class="loading-subtitle">Chargement de votre espace...</div>
</div>

<header>
    <div class="brand">INSTITUT THE BEST COLLEGE</div>

    <nav>
        <a href="{{ url_for('home') }}">Accueil</a>

        {% if user %}
            {% if user.role == 'admin' %}
                <a href="{{ url_for('admin') }}">Administration</a>
                <a href="{{ url_for('students') }}">Élèves</a>
                <a href="{{ url_for('publications') }}">Annonces</a>
            {% else %}
                <a href="{{ url_for('feed') }}">Communauté</a>
                <a href="{{ url_for('student') }}">Mon espace</a>
            {% endif %}

            <a href="{{ url_for('logout') }}">Déconnexion</a>
        {% else %}
            <a href="{{ url_for('login') }}">Connexion</a>
            <a href="{{ url_for('register') }}">Inscription</a>
        {% endif %}
    </nav>
</header>

<div class="container">
    {% for message in get_flashed_messages() %}
        <div class="flash">{{ message }}</div>
    {% endfor %}

    {{ content }}
</div>

<footer>
    © 2026 INSTITUT THE BEST COLLEGE. Tous droits réservés.
</footer>

<script>
(function () {
    const loader = document.getElementById("loading-screen");
    let safetyTimer = null;

    function hideLoader() {
        if (loader) loader.classList.add("hide");
        if (safetyTimer) { clearTimeout(safetyTimer); safetyTimer = null; }
    }

    function showLoader() {
        if (loader) loader.classList.remove("hide");
        if (safetyTimer) clearTimeout(safetyTimer);
        // Filet de sécurité : on cache le loader après 8s même si rien ne se passe
        safetyTimer = setTimeout(hideLoader, 8000);
    }

    window.addEventListener("load", hideLoader);
    window.addEventListener("pageshow", hideLoader);

    // Navigation par liens (on ignore les liens qui ne naviguent pas)
    document.querySelectorAll("a").forEach(function (link) {
        link.addEventListener("click", function (event) {
            if (
                event.ctrlKey || event.metaKey || event.shiftKey ||
                event.button !== 0 ||
                link.target === "_blank" ||
                !link.getAttribute("href") ||
                link.getAttribute("href") === "#" ||
                link.getAttribute("href").startsWith("javascript:") ||
                link.hasAttribute("download")
            ) {
                return;
            }
            showLoader();
        });
    });

    // Soumission de formulaires
    document.querySelectorAll("form").forEach(function (form) {
        form.addEventListener("submit", function (event) {
            if (!form.checkValidity()) return;

            showLoader();

            const button = event.submitter ||
                form.querySelector("button[type='submit'], button:not([type])");

            if (button) {
                button.disabled = true;
                button.innerHTML = '<span class="btn-loader"></span> Chargement...';
            }
        });
    });
})();
</script>

</body>
</html>
"""


def page(title, template, **context):
    user = current_user()

    html = render_template_string(
        template,
        user=user,
        **context
    )

    return render_template_string(
        BASE,
        title=title,
        content=Markup(html),
        user=user
    )


# =====================================================
# PUBLIC HOMEPAGE
# =====================================================

@app.route("/")
def home():
    con = db()
    announcements = con.execute("""
        SELECT * FROM announcements
        ORDER BY id DESC LIMIT 10
    """).fetchall()
    con.close()

    return page("Accueil", """
    <div class="card">
        <h1>Bienvenue à INSTITUT THE BEST COLLEGE</h1>
        <p>La plateforme numérique de notre établissement.</p>

        {% if not user %}
            <a class="btn" href="{{ url_for('register') }}">Créer un compte élève</a>
            <a class="btn btn-grey" href="{{ url_for('login') }}">Se connecter</a>
        {% endif %}
    </div>

    <h2>Actualités de l'établissement</h2>

    {% for a in announcements %}
        <div class="card">
            <h3>{{ a.title }}</h3>
            <p>{{ a.content }}</p>
            {% if a.photo %}
                <img class="post-photo" src="{{ url_for('static', filename='uploads/' + a.photo) }}">
            {% endif %}
            {% if a.event_date %}
                <p class="small">Date : {{ a.event_date }}</p>
            {% endif %}
        </div>
    {% else %}
        <div class="card">Aucune annonce pour le moment.</div>
    {% endfor %}
    """, announcements=announcements)


# =====================================================
# REGISTRATION
# =====================================================

@app.route("/register", methods=["GET", "POST"])
def register():
    con = db()
    classes = con.execute("SELECT * FROM classes ORDER BY name").fetchall()

    if request.method == "POST":
        fullname = request.form.get("fullname", "").strip()
        username = request.form.get("username", "").strip().lower()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        class_id = request.form.get("class_id")

        if not fullname or not username or not email or not password:
            flash("Remplis tous les champs.")
        elif len(password) < 10:
            flash("Le mot de passe doit contenir au moins 10 caractères.")
        elif not class_id:
            flash("Choisis une classe.")
        else:
            try:
                photo = save_image(request.files.get("photo"))

                if not photo:
                    raise ValueError("Une photo est obligatoire.")

                con.execute("""
                    INSERT INTO users
                    (fullname, username, email, password, role, status, photo, class_id)
                    VALUES (?, ?, ?, ?, 'student', 'pending', ?, ?)
                """, (
                    fullname,
                    username,
                    email,
                    generate_password_hash(password),
                    photo,
                    int(class_id)
                ))

                con.commit()
                flash("Inscription envoyée. Attends l'approbation de l'administration.")
                con.close()
                return redirect(url_for("login"))

            except ValueError as error:
                flash(str(error))

            except sqlite3.IntegrityError:
                flash("Cet email ou ce nom d'utilisateur est déjà utilisé.")

    con.close()

    return page("Inscription", """
    <div class="card">
        <h1>Inscription des élèves</h1>

        <form method="POST" enctype="multipart/form-data">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">

            <label>Nom complet</label>
            <input name="fullname" required>

            <label>Nom d'utilisateur</label>
            <input name="username" required>

            <label>Adresse email</label>
            <input type="email" name="email" required>

            <label>Classe</label>
            <select name="class_id" required>
                <option value="">Choisir une classe</option>
                {% for c in classes %}
                    <option value="{{ c.id }}">{{ c.name }}</option>
                {% endfor %}
            </select>

            <label>Photo de profil</label>
            <input type="file" name="photo" accept="image/jpeg,image/png,image/webp" required>

            <label>Mot de passe</label>
            <input type="password" name="password" minlength="10" required>

            <button>Envoyer mon inscription</button>
        </form>
    </div>
    """, classes=classes)


# =====================================================
# LOGIN / LOGOUT
# =====================================================

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        con = db()
        user = con.execute(
            "SELECT * FROM users WHERE email = ?",
            (email,)
        ).fetchone()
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

                if user["role"] == "admin":
                    return redirect(url_for("admin"))

                return redirect(url_for("feed"))

        else:
            flash("Email ou mot de passe incorrect.")

    return page("Connexion", """
    <div class="card">
        <h1>Connexion</h1>

        <form method="POST">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">

            <label>Email</label>
            <input type="email" name="email" required>

            <label>Mot de passe</label>
            <input type="password" name="password" required>

            <button>Se connecter</button>
        </form>
    </div>
    """)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


# =====================================================
# ADMIN DASHBOARD
# =====================================================

@app.route("/admin")
@admin_required
def admin():
    con = db()

    total = con.execute(
        "SELECT COUNT(*) FROM users WHERE role='student'"
    ).fetchone()[0]

    pending = con.execute(
        "SELECT COUNT(*) FROM users WHERE status='pending'"
    ).fetchone()[0]

    banned = con.execute(
        "SELECT COUNT(*) FROM users WHERE status='banned'"
    ).fetchone()[0]

    posts = con.execute(
        "SELECT COUNT(*) FROM posts"
    ).fetchone()[0]

    con.close()

    return page("Administration", """
    <h1>Tableau d'administration</h1>
    <p class="small">Espace privé de gestion de l'établissement.</p>

    <div class="grid">
        <div class="card">
            <div class="small">Élèves inscrits</div>
            <div class="stat">{{ total }}</div>
        </div>

        <div class="card">
            <div class="small">Inscriptions en attente</div>
            <div class="stat">{{ pending }}</div>
        </div>

        <div class="card">
            <div class="small">Comptes bannis</div>
            <div class="stat">{{ banned }}</div>
        </div>

        <div class="card">
            <div class="small">Publications</div>
            <div class="stat">{{ posts }}</div>
        </div>
    </div>

    <div class="card">
        <h2>Gestion</h2>
        <p><a class="btn" href="{{ url_for('students') }}">Liste Excel des élèves</a></p>
        <p><a class="btn" href="{{ url_for('classes') }}">Gérer les classes</a></p>
        <p><a class="btn" href="{{ url_for('teachers') }}">Gérer les enseignants</a></p>
        <p><a class="btn" href="{{ url_for('admin_grades') }}">Gérer les notes</a></p>
        <p><a class="btn" href="{{ url_for('publications') }}">Gérer les annonces</a></p>
        <p><a class="btn" href="{{ url_for('admin_posts') }}">Modérer les publications</a></p>
    </div>
    """, total=total, pending=pending, banned=banned, posts=posts)


# =====================================================
# STUDENT EXCEL TABLE - ADMIN ONLY
# =====================================================

@app.route("/admin/students")
@admin_required
def students():
    con = db()

    rows = con.execute("""
        SELECT users.*, classes.name AS class_name
        FROM users
        LEFT JOIN classes ON users.class_id = classes.id
        WHERE users.role = 'student'
        ORDER BY users.id DESC
    """).fetchall()

    con.close()

    return page("Liste des élèves", """
    <div class="card">
        <h1>Registre des élèves</h1>
        <p class="small">Ce tableau est exclusivement réservé à l'administration.</p>

        <div class="table-wrap">
        <table>
            <thead>
                <tr>
                    <th>Photo</th>
                    <th>Nom complet</th>
                    <th>Utilisateur</th>
                    <th>Email</th>
                    <th>Classe</th>
                    <th>Statut</th>
                    <th>Actions</th>
                </tr>
            </thead>

            <tbody>
            {% for s in rows %}
                <tr>
                    <td>
                        {% if s.photo %}
                            <img class="avatar" src="{{ url_for('static', filename='uploads/' + s.photo) }}">
                        {% endif %}
                    </td>

                    <td>{{ s.fullname }}</td>
                    <td>{{ s.username }}</td>
                    <td>{{ s.email }}</td>
                    <td>{{ s.class_name or 'Non définie' }}</td>
                    <td>{{ s.status }}</td>

                    <td>
                        {% if s.status == 'pending' %}
                            <form method="POST" action="{{ url_for('approve', user_id=s.id) }}">
                                <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                                <button>Approuver</button>
                            </form>
                        {% endif %}

                        {% if s.status == 'banned' %}
                            <form method="POST" action="{{ url_for('unban', user_id=s.id) }}">
                                <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                                <button>Réactiver</button>
                            </form>
                        {% elif s.status == 'active' %}
                            <form method="POST" action="{{ url_for('ban', user_id=s.id) }}">
                                <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                                <button class="btn-red">Bannir</button>
                            </form>
                        {% endif %}
                    </td>
                </tr>
            {% else %}
                <tr><td colspan="7">Aucun élève inscrit.</td></tr>
            {% endfor %}
            </tbody>
        </table>
        </div>
    </div>
    """, rows=rows)


@app.route("/admin/approve/<int:user_id>", methods=["POST"])
@admin_required
def approve(user_id):
    con = db()
    con.execute("""
        UPDATE users SET status='active'
        WHERE id=? AND role='student' AND status='pending'
    """, (user_id,))
    con.commit()
    con.close()

    flash("Inscription approuvée.")
    return redirect(url_for("students"))


@app.route("/admin/ban/<int:user_id>", methods=["POST"])
@admin_required
def ban(user_id):
    con = db()
    con.execute("""
        UPDATE users SET status='banned'
        WHERE id=? AND role='student'
    """, (user_id,))
    con.commit()
    con.close()

    flash("Compte de l'élève suspendu.")
    return redirect(url_for("students"))


@app.route("/admin/unban/<int:user_id>", methods=["POST"])
@admin_required
def unban(user_id):
    con = db()
    con.execute("""
        UPDATE users SET status='active'
        WHERE id=? AND role='student' AND status='banned'
    """, (user_id,))
    con.commit()
    con.close()

    flash("Compte réactivé.")
    return redirect(url_for("students"))


# =====================================================
# CLASSES
# =====================================================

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
            <input name="name" placeholder="Exemple : 3e A" required>
            <button>Ajouter la classe</button>
        </form>
    </div>

    <div class="card">
        <h2>Classes existantes</h2>

        <div class="table-wrap">
        <table>
            <thead>
                <tr><th>Nom</th><th>Actions</th></tr>
            </thead>
            <tbody>
            {% for c in rows %}
                <tr>
                    <td>
                        <form method="POST" action="{{ url_for('edit_class', class_id=c.id) }}" style="display:flex;gap:8px;align-items:center;margin:0">
                            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                            <input name="name" value="{{ c.name }}" required style="margin:0">
                            <button>Renommer</button>
                        </form>
                    </td>
                    <td>
                        <form method="POST" action="{{ url_for('delete_class', class_id=c.id) }}" style="margin:0">
                            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                            <button class="btn-red">Supprimer</button>
                        </form>
                    </td>
                </tr>
            {% else %}
                <tr><td colspan="2">Aucune classe.</td></tr>
            {% endfor %}
            </tbody>
        </table>
        </div>
    </div>
    """, rows=rows)


@app.route("/admin/classes/<int:class_id>/edit", methods=["POST"])
@admin_required
def edit_class(class_id):
    name = request.form.get("name", "").strip()

    if name:
        con = db()
        try:
            con.execute("UPDATE classes SET name=? WHERE id=?", (name, class_id))
            con.commit()
            flash("Classe renommée.")
        except sqlite3.IntegrityError:
            flash("Ce nom de classe existe déjà.")
        con.close()

    return redirect(url_for("classes"))


@app.route("/admin/classes/<int:class_id>/delete", methods=["POST"])
@admin_required
def delete_class(class_id):
    con = db()
    con.execute("UPDATE users SET class_id=NULL WHERE class_id=?", (class_id,))
    con.execute("DELETE FROM classes WHERE id=?", (class_id,))
    con.commit()
    con.close()

    flash("Classe supprimée.")
    return redirect(url_for("classes"))


# =====================================================
# TEACHERS
# =====================================================

@app.route("/admin/teachers", methods=["GET", "POST"])
@admin_required
def teachers():
    con = db()

    if request.method == "POST":
        fullname = request.form.get("fullname", "").strip()
        subject = request.form.get("subject", "").strip()
        email = request.form.get("email", "").strip()

        if fullname and subject:
            con.execute("""
                INSERT INTO teachers(fullname, subject, email)
                VALUES (?, ?, ?)
            """, (fullname, subject, email))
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
            <input name="email" type="email" placeholder="Email">
            <button>Ajouter</button>
        </form>
    </div>

    <div class="card">
        <h2>Liste des enseignants</h2>

        <div class="table-wrap">
        <table>
            <thead>
                <tr><th>Nom</th><th>Matière</th><th>Email</th><th>Actions</th></tr>
            </thead>
            <tbody>
            {% for t in rows %}
                <tr>
                    <td>
                        <form method="POST" action="{{ url_for('edit_teacher', teacher_id=t.id) }}" style="display:flex;gap:6px;flex-wrap:wrap;margin:0">
                            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                            <input name="fullname" value="{{ t.fullname }}" required style="margin:0">
                            <input name="subject" value="{{ t.subject }}" required style="margin:0">
                            <input name="email" value="{{ t.email or '' }}" style="margin:0">
                            <button>Mettre à jour</button>
                        </form>
                    </td>
                    <td>
                        <form method="POST" action="{{ url_for('delete_teacher', teacher_id=t.id) }}" style="margin:0">
                            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                            <button class="btn-red">Supprimer</button>
                        </form>
                    </td>
                </tr>
            {% else %}
                <tr><td colspan="4">Aucun enseignant.</td></tr>
            {% endfor %}
            </tbody>
        </table>
        </div>
    </div>
    """, rows=rows)


@app.route("/admin/teachers/<int:teacher_id>/edit", methods=["POST"])
@admin_required
def edit_teacher(teacher_id):
    fullname = request.form.get("fullname", "").strip()
    subject = request.form.get("subject", "").strip()
    email = request.form.get("email", "").strip()

    if fullname and subject:
        con = db()
        con.execute("""
            UPDATE teachers SET fullname=?, subject=?, email=?
            WHERE id=?
        """, (fullname, subject, email, teacher_id))
        con.commit()
        con.close()
        flash("Enseignant mis à jour.")

    return redirect(url_for("teachers"))


@app.route("/admin/teachers/<int:teacher_id>/delete", methods=["POST"])
@admin_required
def delete_teacher(teacher_id):
    con = db()
    con.execute("DELETE FROM teachers WHERE id=?", (teacher_id,))
    con.commit()
    con.close()

    flash("Enseignant supprimé.")
    return redirect(url_for("teachers"))


# =====================================================
# GRADES
# =====================================================

@app.route("/admin/grades", methods=["GET", "POST"])
@admin_required
def admin_grades():
    con = db()

    if request.method == "POST":
        student_id = request.form.get("student_id")
        subject = request.form.get("subject", "").strip()
        score = request.form.get("score")
        period = request.form.get("period")
        year = request.form.get("year", "").strip()

        try:
            score_value = float(score)

            student = con.execute("""
                SELECT id FROM users
                WHERE id=? AND role='student' AND status='active'
            """, (student_id,)).fetchone()

            if not student or not subject or not year:
                raise ValueError

            if not 0 <= score_value <= 20:
                raise ValueError

            if period not in ("T1", "T2", "T3"):
                raise ValueError

            con.execute("""
                INSERT INTO grades
                (student_id, subject, score, period, school_year)
                VALUES (?, ?, ?, ?, ?)
            """, (student_id, subject, score_value, period, year))

            con.commit()
            flash("Note enregistrée.")

        except (ValueError, TypeError):
            flash("Vérifie les informations et la note sur 20.")

    students_list = con.execute("""
        SELECT id, fullname FROM users
        WHERE role='student' AND status='active'
        ORDER BY fullname
    """).fetchall()

    grades = con.execute("""
        SELECT grades.*, users.fullname
        FROM grades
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
                {% for s in students_list %}
                    <option value="{{ s.id }}">{{ s.fullname }}</option>
                {% endfor %}
            </select>

            <input name="subject" placeholder="Matière" required>
            <input type="number" name="score" min="0" max="20" step="0.01" placeholder="Note sur 20" required>

            <select name="period">
                <option value="T1">Trimestre 1</option>
                <option value="T2">Trimestre 2</option>
                <option value="T3">Trimestre 3</option>
            </select>

            <input name="year" placeholder="Année scolaire : 2026-2027" required>

            <button>Enregistrer la note</button>
        </form>
    </div>

    <div class="card">
        <h2>Notes enregistrées</h2>
        <div class="table-wrap">
        <table>
            <tr><th>Élève</th><th>Matière</th><th>Note</th><th>Période</th><th>Année</th><th>Action</th></tr>
            {% for g in grades %}
                <tr>
                    <td>{{ g.fullname }}</td>
                    <td>{{ g.subject }}</td>
                    <td>{{ g.score }}/20</td>
                    <td>{{ g.period }}</td>
                    <td>{{ g.school_year }}</td>
                    <td>
                        <form method="POST" action="{{ url_for('delete_grade', grade_id=g.id) }}" style="margin:0">
                            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                            <button class="btn-red">Supprimer</button>
                        </form>
                    </td>
                </tr>
            {% endfor %}
        </table>
        </div>
    </div>
    """, students_list=students_list, grades=grades)


@app.route("/admin/grades/<int:grade_id>/delete", methods=["POST"])
@admin_required
def delete_grade(grade_id):
    con = db()
    con.execute("DELETE FROM grades WHERE id=?", (grade_id,))
    con.commit()
    con.close()

    flash("Note supprimée.")
    return redirect(url_for("admin_grades"))


# =====================================================
# STUDENT PROFILE
# =====================================================

@app.route("/student")
@student_required
def student():
    user = current_user()

    con = db()

    grades = con.execute("""
        SELECT * FROM grades
        WHERE student_id=?
        ORDER BY id DESC
    """, (user["id"],)).fetchall()

    con.close()

    return page("Mon espace", """
    <div class="card">
        <h1>Mon espace élève</h1>

        {% if user.photo %}
            <img class="avatar" style="width:90px;height:90px"
            src="{{ url_for('static', filename='uploads/' + user.photo) }}">
        {% endif %}

        <h2>{{ user.fullname }}</h2>
        <p>Nom utilisateur : {{ user.username }}</p>
        <p>Email : {{ user.email }}</p>
        <p>Statut : {{ user.status }}</p>
    </div>

    <div class="card">
        <h2>Mes notes</h2>
        <div class="table-wrap">
        <table>
            <tr><th>Matière</th><th>Note</th><th>Trimestre</th><th>Année</th></tr>
            {% for g in grades %}
                <tr>
                    <td>{{ g.subject }}</td>
                    <td>{{ g.score }}/20</td>
                    <td>{{ g.period }}</td>
                    <td>{{ g.school_year }}</td>
                </tr>
            {% else %}
                <tr><td colspan="4">Aucune note disponible.</td></tr>
            {% endfor %}
        </table>
        </div>
    </div>
    """, grades=grades)


# =====================================================
# SOCIAL NETWORK - FACEBOOK STYLE
# =====================================================

@app.route("/feed")
@student_required
def feed():
    user = current_user()

    try:
        page_num = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page_num = 1

    offset = (page_num - 1) * FEED_PER_PAGE

    con = db()

    posts = con.execute("""
        SELECT
            posts.*,
            users.fullname,
            users.username,
            users.photo AS user_photo,
            (SELECT COUNT(*) FROM likes WHERE likes.post_id=posts.id) AS like_count,
            (SELECT COUNT(*) FROM comments WHERE comments.post_id=posts.id) AS comment_count,
            EXISTS(
                SELECT 1 FROM likes
                WHERE likes.post_id=posts.id AND likes.user_id=?
            ) AS liked
        FROM posts
        JOIN users ON posts.user_id=users.id
        WHERE posts.hidden=0
          AND users.status='active'
        ORDER BY posts.id DESC
        LIMIT ? OFFSET ?
    """, (user["id"], FEED_PER_PAGE, offset)).fetchall()

    comments = {}

    for post in posts:
        comments[post["id"]] = con.execute("""
            SELECT comments.*, users.fullname
            FROM comments
            JOIN users ON comments.user_id=users.id
            WHERE comments.post_id=?
            ORDER BY comments.id ASC LIMIT 20
        """, (post["id"],)).fetchall()

    total_posts = con.execute("""
        SELECT COUNT(*) FROM posts
        JOIN users ON posts.user_id=users.id
        WHERE posts.hidden=0 AND users.status='active'
    """).fetchone()[0]

    con.close()

    total_pages = max(1, (total_posts + FEED_PER_PAGE - 1) // FEED_PER_PAGE)

    return page("Communauté", """
    <div class="card">
        <h1>Communauté des élèves</h1>
        <p class="small">Partage tes idées et découvre les publications de ton établissement.</p>
    </div>

    <div class="card">
        <h2>Créer une publication</h2>

        <form method="POST" action="{{ url_for('create_post') }}" enctype="multipart/form-data">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">

            <textarea name="content" maxlength="3000" placeholder="Quoi de neuf ?"></textarea>

            <label>Ajouter une photo</label>
            <input type="file" name="photo" accept="image/jpeg,image/png,image/webp">

            <button>Publier</button>
        </form>
    </div>

    {% for p in posts %}
        <div class="card">
            <div class="post-head">
                {% if p.user_photo %}
                    <img class="avatar" src="{{ url_for('static', filename='uploads/' + p.user_photo) }}">
                {% else %}
                    <div class="avatar"></div>
                {% endif %}

                <div>
                    <b>{{ p.fullname }}</b><br>
                    <span class="small">@{{ p.username }} · {{ p.created_at }}</span>
                </div>
            </div>

            {% if p.content %}
                <p style="white-space:pre-wrap">{{ p.content }}</p>
            {% endif %}

            {% if p.photo %}
                <img class="post-photo" src="{{ url_for('static', filename='uploads/' + p.photo) }}">
            {% endif %}

            <p class="small">{{ p.like_count }} J'aime · {{ p.comment_count }} commentaires</p>

            <div class="post-actions">
                <form method="POST" action="{{ url_for('like_post', post_id=p.id) }}">
                    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                    <button>{{ 'Aimé' if p.liked else 'J’aime' }}</button>
                </form>
            </div>

            {% for c in comments[p.id] %}
                <div class="comment">
                    <b>{{ c.fullname }}</b> : {{ c.content }}
                </div>
            {% endfor %}

            <form method="POST" action="{{ url_for('comment_post', post_id=p.id) }}">
                <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                <input name="content" maxlength="1000" placeholder="Écrire un commentaire..." required>
                <button>Commenter</button>
            </form>

            {% if p.user_id == user.id %}
                <form method="POST" action="{{ url_for('delete_post', post_id=p.id) }}">
                    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                    <button class="btn-red">Supprimer ma publication</button>
                </form>
            {% endif %}
        </div>
    {% else %}
        <div class="card">Aucune publication pour le moment.</div>
    {% endfor %}

    {% if total_pages > 1 %}
        <div class="pagination">
            {% if page_num > 1 %}
                <a href="{{ url_for('feed', page=page_num-1) }}">« Précédent</a>
            {% endif %}

            <span class="current">Page {{ page_num }} / {{ total_pages }}</span>

            {% if page_num < total_pages %}
                <a href="{{ url_for('feed', page=page_num+1) }}">Suivant »</a>
            {% endif %}
        </div>
    {% endif %}
    """, posts=posts, comments=comments, page_num=page_num, total_pages=total_pages)


@app.route("/post/create", methods=["POST"])
@student_required
def create_post():
    user = current_user()

    content = request.form.get("content", "").strip()

    try:
        photo = save_image(request.files.get("photo"))

        if not content and not photo:
            flash("Ajoute un texte ou une photo.")
            return redirect(url_for("feed"))

        con = db()

        con.execute("""
            INSERT INTO posts(user_id, content, photo)
            VALUES (?, ?, ?)
        """, (user["id"], content, photo))

        con.commit()
        con.close()

        flash("Publication envoyée.")

    except ValueError as error:
        flash(str(error))

    return redirect(url_for("feed"))


@app.route("/post/like/<int:post_id>", methods=["POST"])
@student_required
def like_post(post_id):
    user = current_user()

    con = db()

    post = con.execute("""
        SELECT id FROM posts
        WHERE id=? AND hidden=0
    """, (post_id,)).fetchone()

    if post:
        existing = con.execute("""
            SELECT id FROM likes
            WHERE post_id=? AND user_id=?
        """, (post_id, user["id"])).fetchone()

        if existing:
            con.execute("DELETE FROM likes WHERE id=?", (existing["id"],))
        else:
            con.execute("""
                INSERT INTO likes(post_id, user_id)
                VALUES (?, ?)
            """, (post_id, user["id"]))

    con.commit()
    con.close()

    return redirect(url_for("feed"))


@app.route("/post/comment/<int:post_id>", methods=["POST"])
@student_required
def comment_post(post_id):
    user = current_user()
    content = request.form.get("content", "").strip()

    if content:
        con = db()

        post = con.execute("""
            SELECT id FROM posts
            WHERE id=? AND hidden=0
        """, (post_id,)).fetchone()

        if post:
            con.execute("""
                INSERT INTO comments(post_id, user_id, content)
                VALUES (?, ?, ?)
            """, (post_id, user["id"], content[:1000]))

            con.commit()

        con.close()

    return redirect(url_for("feed"))


@app.route("/post/delete/<int:post_id>", methods=["POST"])
@student_required
def delete_post(post_id):
    user = current_user()

    con = db()
    post = con.execute("""
        SELECT * FROM posts WHERE id=?
    """, (post_id,)).fetchone()

    if post and post["user_id"] == user["id"]:
        con.execute("DELETE FROM posts WHERE id=?", (post_id,))
        con.commit()

        if post["photo"]:
            try:
                (UPLOAD_DIR / post["photo"]).unlink(missing_ok=True)
            except TypeError:
                # Python < 3.8
                p = UPLOAD_DIR / post["photo"]
                if p.exists():
                    p.unlink()

    con.close()

    return redirect(url_for("feed"))


# =====================================================
# ADMIN POST MODERATION
# =====================================================

@app.route("/admin/posts")
@admin_required
def admin_posts():
    con = db()

    posts = con.execute("""
        SELECT posts.*, users.fullname
        FROM posts
        JOIN users ON posts.user_id=users.id
        ORDER BY posts.id DESC
    """).fetchall()

    con.close()

    return page("Modération", """
    <div class="card">
        <h1>Modération des publications</h1>

        {% for p in posts %}
            <div class="card">
                <b>{{ p.fullname }}</b>
                <p>{{ p.content }}</p>

                {% if p.photo %}
                    <img class="post-photo" src="{{ url_for('static', filename='uploads/' + p.photo) }}">
                {% endif %}

                <p class="small">Statut : {{ 'Masquée' if p.hidden else 'Visible' }}</p>

                <form method="POST" action="{{ url_for('moderate_post', post_id=p.id) }}">
                    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">

                    {% if p.hidden %}
                        <button>Rendre visible</button>
                    {% else %}
                        <button class="btn-red">Masquer</button>
                    {% endif %}
                </form>
            </div>
        {% else %}
            Aucune publication.
        {% endfor %}
    </div>
    """, posts=posts)


@app.route("/admin/posts/<int:post_id>/moderate", methods=["POST"])
@admin_required
def moderate_post(post_id):
    con = db()

    con.execute("""
        UPDATE posts
        SET hidden = CASE WHEN hidden=0 THEN 1 ELSE 0 END
        WHERE id=?
    """, (post_id,))

    con.commit()
    con.close()

    flash("Publication modifiée.")
    return redirect(url_for("admin_posts"))


# =====================================================
# ADMIN ANNOUNCEMENTS
# =====================================================

@app.route("/admin/publications", methods=["GET", "POST"])
@admin_required
def publications():
    con = db()

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        content = request.form.get("content", "").strip()
        event_date = request.form.get("event_date", "").strip()

        try:
            photo = save_image(request.files.get("photo"))

            if title and content:
                con.execute("""
                    INSERT INTO announcements(title, content, photo, event_date)
                    VALUES (?, ?, ?, ?)
                """, (title, content, photo, event_date))

                con.commit()
                flash("Annonce publiée.")

        except ValueError as error:
            flash(str(error))

    rows = con.execute("""
        SELECT * FROM announcements ORDER BY id DESC
    """).fetchall()

    con.close()

    return page("Annonces", """
    <div class="card">
        <h1>Publier une annonce</h1>

        <form method="POST" enctype="multipart/form-data">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">

            <input name="title" placeholder="Titre de l'annonce" required>

            <textarea name="content" placeholder="Contenu de l'annonce" required></textarea>

            <label>Date de l'événement ou du congé</label>
            <input type="date" name="event_date">

            <label>Photo ou affiche</label>
            <input type="file" name="photo" accept="image/jpeg,image/png,image/webp">

            <button>Publier l'annonce</button>
        </form>
    </div>

    <div class="card">
        <h2>Annonces publiées</h2>

        {% for a in rows %}
            <div class="card">
                <form method="POST" action="{{ url_for('edit_announcement', announcement_id=a.id) }}">
                    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">

                    <input name="title" value="{{ a.title }}" required>
                    <textarea name="content" required>{{ a.content }}</textarea>
                    <input type="date" name="event_date" value="{{ a.event_date or '' }}">

                    <button>Mettre à jour</button>
                </form>

                {% if a.photo %}
                    <img class="post-photo" src="{{ url_for('static', filename='uploads/' + a.photo) }}">
                {% endif %}

                <form method="POST" action="{{ url_for('delete_announcement', announcement_id=a.id) }}">
                    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
                    <button class="btn-red">Supprimer l'annonce</button>
                </form>
            </div>
        {% else %}
            Aucune annonce.
        {% endfor %}
    </div>
    """, rows=rows)


@app.route("/admin/publications/<int:announcement_id>/edit", methods=["POST"])
@admin_required
def edit_announcement(announcement_id):
    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    event_date = request.form.get("event_date", "").strip()

    if title and content:
        con = db()
        con.execute("""
            UPDATE announcements
            SET title=?, content=?, event_date=?
            WHERE id=?
        """, (title, content, event_date, announcement_id))
        con.commit()
        con.close()
        flash("Annonce mise à jour.")

    return redirect(url_for("publications"))


@app.route("/admin/publications/<int:announcement_id>/delete", methods=["POST"])
@admin_required
def delete_announcement(announcement_id):
    con = db()
    row = con.execute(
        "SELECT photo FROM announcements WHERE id=?", (announcement_id,)
    ).fetchone()

    con.execute("DELETE FROM announcements WHERE id=?", (announcement_id,))
    con.commit()
    con.close()

    if row and row["photo"]:
        try:
            (UPLOAD_DIR / row["photo"]).unlink(missing_ok=True)
        except TypeError:
            p = UPLOAD_DIR / row["photo"]
            if p.exists():
                p.unlink()

    flash("Annonce supprimée.")
    return redirect(url_for("publications"))


# =====================================================
# ERRORS
# =====================================================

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
        <p>La taille maximale autorisée est de 5 Mo.</p>
        <a class="btn" href="{{ url_for('home') }}">Retour</a>
    </div>
    """), 413


# =====================================================
# START
# =====================================================

if __name__ == "__main__":
    create_admin()

    print("\n====================================")
    print(" INSTITUT THE BEST COLLEGE")
    print("====================================")
    print("Adresse locale : http://127.0.0.1:5000")
    print("Administration :", ADMIN_EMAIL)
    print("====================================\n")

    app.run(host="0.0.0.0", port=5000, debug=False)