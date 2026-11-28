
import os
import sqlite3
import secrets
import getpass
from functools import wraps
from pathlib import Path
from datetime import datetime, timezone

from flask import (
    Flask, request, redirect, url_for,
    session, render_template_string, flash, abort
)
from flask_wtf.csrf import CSRFProtect
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.security import generate_password_hash, check_password_hash


# ==========================================
# CONFIGURATION
# ==========================================

app = Flask(__name__)

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "myles_social.db"
KEY_PATH = BASE_DIR / ".secret_key"

if os.environ.get("FLASK_SECRET_KEY"):
    app.secret_key = os.environ["FLASK_SECRET_KEY"]
elif KEY_PATH.exists():
    app.secret_key = KEY_PATH.read_text().strip()
else:
    key = secrets.token_hex(32)
    KEY_PATH.write_text(key)
    app.secret_key = key

ADMIN_EMAIL = "myleszeng5@gmail.com"

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "1",
    PERMANENT_SESSION_LIFETIME=3600 * 8,
    MAX_CONTENT_LENGTH=2 * 1024 * 1024
)

CSRFProtect(app)

limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=["200 per day", "60 per hour"],
    storage_uri="memory://"
)


# ==========================================
# BASE DE DONNÉES
# ==========================================

def connect_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db


def init_db():
    with connect_db() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            );
        """)

        admin = db.execute(
            "SELECT id FROM users WHERE email = ?",
            (ADMIN_EMAIL,)
        ).fetchone()

        if not admin:
            print("\n--- CONFIGURATION ADMINISTRATEUR ---")
            print("Email :", ADMIN_EMAIL)

            while True:
                password = getpass.getpass(
                    "Choisis ton mot de passe administrateur : "
                )

                if len(password) < 14:
                    print("Choisis au moins 14 caractères.")
                    continue

                confirmation = getpass.getpass(
                    "Confirme ton mot de passe : "
                )

                if password != confirmation:
                    print("Les mots de passe ne correspondent pas.")
                    continue

                break

            db.execute("""
                INSERT INTO users
                (username, email, password, role, created_at)
                VALUES (?, ?, ?, ?, ?)
            """, (
                "MylesAdmin",
                ADMIN_EMAIL,
                generate_password_hash(password),
                "admin",
                datetime.now(timezone.utc).isoformat()
            ))

            print("Compte administrateur créé.\n")


init_db()


# ==========================================
# AUTHENTIFICATION
# ==========================================

def current_user():
    user_id = session.get("user_id")

    if not user_id:
        return None

    with connect_db() as db:
        return db.execute(
            "SELECT * FROM users WHERE id = ?",
            (user_id,)
        ).fetchone()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user():
            flash("Connecte-toi pour continuer.", "error")
            return redirect(url_for("login"))

        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()

        if not user or user["role"] != "admin":
            abort(403)

        return view(*args, **kwargs)

    return wrapped


# ==========================================
# DESIGN GLOBAL
# ==========================================

LAYOUT = """
<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title }} | MYLES SOCIAL</title>

<style>
:root {
    --bg: #f7f8fa;
    --surface: #ffffff;
    --text: #202938;
    --muted: #7b8493;
    --border: #e6e9ee;
    --primary: #365fcb;
    --primary-hover: #294eae;
    --danger: #c24141;
}

* {
    box-sizing: border-box;
}

body {
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: Inter, -apple-system, BlinkMacSystemFont,
                 "Segoe UI", sans-serif;
    font-size: 14px;
    line-height: 1.6;
}

a {
    text-decoration: none;
    color: inherit;
}

header {
    height: 68px;
    background: var(--surface);
    border-bottom: 1px solid var(--border);
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 max(calc((100% - 1100px)/2), 20px);
}

.logo {
    font-size: 19px;
    font-weight: 750;
    letter-spacing: -0.7px;
}

.logo span {
    color: var(--primary);
}

nav {
    display: flex;
    gap: 22px;
    align-items: center;
}

nav a {
    color: var(--muted);
    transition: color .18s ease;
}

nav a:hover {
    color: var(--primary);
}

.container {
    width: min(100% - 32px, 760px);
    margin: 38px auto;
}

.wide {
    max-width: 1050px;
}

.card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 23px;
    margin-bottom: 18px;
}

h1, h2, h3, p {
    margin-top: 0;
}

h1 {
    font-size: 26px;
    letter-spacing: -0.8px;
}

h2 {
    font-size: 18px;
}

.muted {
    color: var(--muted);
    font-size: 13px;
}

input, textarea {
    width: 100%;
    border: 1px solid var(--border);
    border-radius: 7px;
    padding: 12px 13px;
    margin: 7px 0 15px;
    background: white;
    color: var(--text);
    font: inherit;
    outline: none;
}

input:focus, textarea:focus {
    border-color: var(--primary);
}

textarea {
    resize: vertical;
    min-height: 110px;
}

button, .btn {
    display: inline-block;
    border: 0;
    border-radius: 7px;
    background: var(--primary);
    color: white;
    padding: 10px 17px;
    font: inherit;
    cursor: pointer;
    transition: background .18s ease;
}

button:hover, .btn:hover {
    background: var(--primary-hover);
}

.danger {
    background: #fff1f1;
    color: var(--danger);
    border: 1px solid #f2dada;
}

.danger:hover {
    background: #fce2e2;
}

.post-content {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    font-size: 15px;
}

.post-head {
    display: flex;
    justify-content: space-between;
    gap: 10px;
    margin-bottom: 15px;
}

.form-card {
    max-width: 440px;
    margin: 50px auto;
}

.flash {
    padding: 12px 15px;
    background: #edf3ff;
    border: 1px solid #d8e4ff;
    color: #294eae;
    border-radius: 7px;
    margin-bottom: 15px;
}

.flash.error {
    background: #fff1f1;
    color: #a52e2e;
    border-color: #f2dada;
}

.stats {
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 16px;
    margin-bottom: 25px;
}

.stat strong {
    display: block;
    font-size: 29px;
    margin-top: 8px;
}

table {
    width: 100%;
    border-collapse: collapse;
    text-align: left;
}

th, td {
    padding: 13px 10px;
    border-bottom: 1px solid var(--border);
}

th {
    color: var(--muted);
    font-weight: 600;
}

footer {
    text-align: center;
    padding: 30px;
    color: var(--muted);
    font-size: 12px;
}

@media(max-width: 600px) {
    header {
        padding: 0 15px;
    }

    nav {
        gap: 11px;
        font-size: 12px;
    }

    .container {
        margin-top: 22px;
    }

    .card {
        padding: 17px;
    }

    .stats {
        grid-template-columns: 1fr 1fr;
    }

    table {
        font-size: 12px;
    }

    th, td {
        padding: 9px 5px;
    }
}
</style>
</head>

<body>

<header>
    <a class="logo" href="/">MYLES <span>SOCIAL</span></a>

    <nav>
        <a href="/">Accueil</a>

        {% if user %}
            {% if user["role"] == "admin" %}
                <a href="/admin">Administration</a>
            {% endif %}
            <a href="/logout">Déconnexion</a>
        {% else %}
            <a href="/login">Connexion</a>
            <a href="/register">Inscription</a>
        {% endif %}
    </nav>
</header>

<div class="container {{ 'wide' if wide else '' }}">

    {% with messages = get_flashed_messages(with_categories=true) %}
        {% for category, message in messages %}
            <div class="flash {{ category }}">{{ message }}</div>
        {% endfor %}
    {% endwith %}

    {{ content|safe }}

</div>

<footer>
    MYLES SOCIAL · A community built with purpose.
</footer>

</body>
</html>
"""


def page(title, content, wide=False):
    return render_template_string(
        LAYOUT,
        title=title,
        content=content,
        user=current_user(),
        wide=wide
    )


# ==========================================
# ACCUEIL ET PUBLICATIONS
# ==========================================

@app.route("/")
def home():
    user = current_user()

    with connect_db() as db:
        posts = db.execute("""
            SELECT posts.*, users.username
            FROM posts
            JOIN users ON users.id = posts.user_id
            ORDER BY posts.id DESC
            LIMIT 100
        """).fetchall()

    content = """
    <div class="card">
        <h1>Un espace pour vos idées.</h1>
        <p class="muted">
            Partagez vos pensées et découvrez celles des autres.
        </p>
    </div>

    {% if user %}
    <div class="card">
        <h2>Créer une publication</h2>
        <form method="post" action="/post">
            <input type="hidden" name="csrf_token"
                   value="{{ csrf_token() }}">
            <textarea name="content"
                maxlength="2000"
                placeholder="Que souhaitez-vous partager ?"
                required></textarea>
            <button type="submit">Publier</button>
        </form>
    </div>
    {% endif %}

    <h2>Fil d'actualité</h2>

    {% for post in posts %}
    <article class="card">
        <div class="post-head">
            <div>
                <strong>{{ post["username"] }}</strong>
                <div class="muted">{{ post["created_at"][:16] }}</div>
            </div>

            {% if user and
                (user["id"] == post["user_id"] or
                 user["role"] == "admin") %}
            <form method="post"
                  action="/delete/{{ post['id'] }}">
                <input type="hidden" name="csrf_token"
                       value="{{ csrf_token() }}">
                <button class="danger" type="submit">
                    Supprimer
                </button>
            </form>
            {% endif %}
        </div>

        <div class="post-content">{{ post["content"] }}</div>
    </article>
    {% else %}
    <div class="card muted">
        Aucune publication pour le moment.
    </div>
    {% endfor %}
    """

    html = render_template_string(
        content,
        posts=posts,
        user=user
    )

    return page("Accueil", html)


# ==========================================
# INSCRIPTION
# ==========================================

@app.route("/register", methods=["GET", "POST"])
@limiter.limit("5 per hour")
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not username or len(username) > 30:
            flash("Identifiant invalide.", "error")

        elif len(password) < 12:
            flash("Le mot de passe doit avoir au moins 12 caractères.", "error")

        elif email == ADMIN_EMAIL:
            flash("Cette adresse ne peut pas être utilisée.", "error")

        else:
            try:
                with connect_db() as db:
                    db.execute("""
                        INSERT INTO users
                        (username, email, password, role, created_at)
                        VALUES (?, ?, ?, 'user', ?)
                    """, (
                        username,
                        email,
                        generate_password_hash(password),
                        datetime.now(timezone.utc).isoformat()
                    ))

                flash("Compte créé. Tu peux te connecter.", "success")
                return redirect(url_for("login"))

            except sqlite3.IntegrityError:
                flash("Cet identifiant ou cet email existe déjà.", "error")

    content = """
    <div class="card form-card">
        <h1>Créer un compte</h1>
        <p class="muted">Rejoignez MYLES SOCIAL.</p>

        <form method="post">
            <input type="hidden" name="csrf_token"
                   value="{{ csrf_token() }}">

            <label>Nom d'utilisateur</label>
            <input name="username" maxlength="30" required>

            <label>Adresse email</label>
            <input name="email" type="email" required>

            <label>Mot de passe</label>
            <input name="password" type="password"
                   minlength="12" required>

            <button type="submit">Créer mon compte</button>
        </form>
    </div>
    """

    return page("Inscription", render_template_string(content))


# ==========================================
# CONNEXION
# ==========================================

@app.route("/login", methods=["GET", "POST"])
@limiter.limit("5 per minute")
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        with connect_db() as db:
            user = db.execute(
                "SELECT * FROM users WHERE email = ?",
                (email,)
            ).fetchone()

        if user and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["id"]
            session.permanent = True

            if user["role"] == "admin":
                return redirect(url_for("admin_dashboard"))

            return redirect(url_for("home"))

        flash("Email ou mot de passe incorrect.", "error")

    content = """
    <div class="card form-card">
        <h1>Connexion</h1>
        <p class="muted">Accédez à votre espace.</p>

        <form method="post">
            <input type="hidden" name="csrf_token"
                   value="{{ csrf_token() }}">

            <label>Email</label>
            <input name="email" type="email" required>

            <label>Mot de passe</label>
            <input name="password" type="password" required>

            <button type="submit">Se connecter</button>
        </form>

        <p class="muted">
            Pas encore de compte ?
            <a href="/register">Inscription</a>
        </p>
    </div>
    """

    return page("Connexion", render_template_string(content))


# ==========================================
# CRÉATION DE PUBLICATION
# ==========================================

@app.route("/post", methods=["POST"])
@login_required
def create_post():
    content = request.form.get("content", "").strip()

    if not content or len(content) > 2000:
        flash("Publication invalide.", "error")
        return redirect(url_for("home"))

    user = current_user()

    with connect_db() as db:
        db.execute("""
            INSERT INTO posts (user_id, content, created_at)
            VALUES (?, ?, ?)
        """, (
            user["id"],
            content,
            datetime.now(timezone.utc).isoformat()
        ))

    return redirect(url_for("home"))


# ==========================================
# SUPPRESSION DES PUBLICATIONS
# ==========================================

@app.route("/delete/<int:post_id>", methods=["POST"])
@login_required
def delete_post(post_id):
    user = current_user()

    with connect_db() as db:
        post = db.execute(
            "SELECT * FROM posts WHERE id = ?",
            (post_id,)
        ).fetchone()

        if post and (
            post["user_id"] == user["id"]
            or user["role"] == "admin"
        ):
            db.execute(
                "DELETE FROM posts WHERE id = ?",
                (post_id,)
            )
            flash("Publication supprimée.", "success")
        else:
            abort(403)

    return redirect(url_for("home"))


# ==========================================
# DÉCONNEXION
# ==========================================

@app.route("/logout", methods=["GET", "POST"])
def logout():
    session.clear()
    return redirect(url_for("home"))


# ==========================================
# ADMINISTRATION
# ==========================================

@app.route("/admin")
@login_required
@admin_required
def admin_dashboard():

    with connect_db() as db:
        users_count = db.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]

        posts_count = db.execute(
            "SELECT COUNT(*) FROM posts"
        ).fetchone()[0]

        users = db.execute("""
            SELECT id, username, email, role, created_at
            FROM users ORDER BY id DESC LIMIT 100
        """).fetchall()

        posts = db.execute("""
            SELECT posts.id, posts.content,
                   users.username
            FROM posts
            JOIN users ON users.id = posts.user_id
            ORDER BY posts.id DESC LIMIT 20
        """).fetchall()

    content = """
    <h1>Administration</h1>
    <p class="muted">Gestion générale de MYLES SOCIAL.</p>

    <div class="stats">
        <div class="card stat">
            <span class="muted">Utilisateurs</span>
            <strong>{{ users_count }}</strong>
        </div>

        <div class="card stat">
            <span class="muted">Publications</span>
            <strong>{{ posts_count }}</strong>
        </div>
    </div>

    <div class="card">
        <h2>Utilisateurs</h2>
        <table>
            <tr>
                <th>Identifiant</th>
                <th>Email</th>
                <th>Rôle</th>
                <th>Action</th>
            </tr>

            {% for u in users %}
            <tr>
                <td>{{ u["username"] }}</td>
                <td>{{ u["email"] }}</td>
                <td>{{ u["role"] }}</td>
                <td>
                    {% if u["role"] != "admin" %}
                    <form method="post"
                          action="/admin/delete-user/{{ u['id'] }}">
                        <input type="hidden" name="csrf_token"
                               value="{{ csrf_token() }}">
                        <button class="danger">Supprimer</button>
                    </form>
                    {% endif %}
                </td>
            </tr>
            {% endfor %}
        </table>
    </div>

    <div class="card">
        <h2>Publications récentes</h2>

        {% for p in posts %}
        <div style="padding:12px 0;border-bottom:1px solid #e6e9ee">
            <strong>{{ p["username"] }}</strong>
            <p>{{ p["content"] }}</p>

            <form method="post"
                  action="/delete/{{ p['id'] }}">
                <input type="hidden" name="csrf_token"
                       value="{{ csrf_token() }}">
                <button class="danger">Supprimer</button>
            </form>
        </div>
        {% endfor %}
    </div>
    """

    html = render_template_string(
        content,
        users=users,
        posts=posts,
        users_count=users_count,
        posts_count=posts_count
    )

    return page("Administration", html, wide=True)


# ==========================================
# SUPPRESSION DES COMPTES
# ==========================================

@app.route("/admin/delete-user/<int:user_id>", methods=["POST"])
@login_required
@admin_required
def delete_user(user_id):

    with connect_db() as db:
        user = db.execute(
            "SELECT * FROM users WHERE id = ?",
            (user_id,)
        ).fetchone()

        if not user:
            abort(404)

        if user["role"] == "admin":
            abort(403)

        db.execute(
            "DELETE FROM posts WHERE user_id = ?",
            (user_id,)
        )

        db.execute(
            "DELETE FROM users WHERE id = ?",
            (user_id,)
        )

    flash("Utilisateur supprimé.", "success")
    return redirect(url_for("admin_dashboard"))


# ==========================================
# ERREURS
# ==========================================

@app.errorhandler(403)
def forbidden(error):
    return page(
        "Accès refusé",
        "<div class='card'><h1>403</h1>"
        "<p>Tu n'as pas l'autorisation d'accéder à cette page.</p>"
        "</div>"
    ), 403


@app.errorhandler(404)
def not_found(error):
    return page(
        "Introuvable",
        "<div class='card'><h1>404</h1>"
        "<p>Cette page n'existe pas.</p></div>"
    ), 404


@app.errorhandler(413)
def too_large(error):
    return page(
        "Fichier trop volumineux",
        "<div class='card'><h1>413</h1>"
        "<p>La requête dépasse la taille autorisée.</p></div>"
    ), 413


# ==========================================
# DÉMARRAGE
# ==========================================

if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False
    )
