import os
import re
import unicodedata
from urllib.parse import quote_plus

from flask import Flask, abort, jsonify, render_template, request
from jinja2 import DictLoader

app = Flask(__name__)

# ----------------------------------------------------------------------
# DONNÉES  (ajoute tes artistes ici : copie un bloc et modifie-le)
# ----------------------------------------------------------------------
GENRES = {
    "rumba": {
        "nom": "Rumba congolaise",
        "texte": "Née dans les années 1940 sur les deux rives du fleuve, entre Kinshasa et Brazzaville. "
                 "Guitares liquides, voix douces, rythme qui invite à danser à deux. "
                 "L’UNESCO l’a inscrite au patrimoine culturel immatériel de l’humanité en 2021.",
    },
    "soukous": {
        "nom": "Soukous",
        "texte": "La rumba accélérée : guitares rapides, section de cuivres, et le sebene, "
                 "ce passage instrumental où la danse monte d’un cran.",
    },
    "ndombolo": {
        "nom": "Ndombolo",
        "texte": "Apparu dans les années 1990, plus nerveux et plus dansé. "
                 "Sa chorégraphie a fait le tour de l’Afrique.",
    },
    "afro-moderne": {
        "nom": "Afro moderne",
        "texte": "La nouvelle génération mélange rumba, afrobeats et rythmes urbains.",
    },
}

ARTISTES = [
    {
        "nom": "Wendo Kolosoy", "genres": ["rumba"], "annees": "1925 – 2008", "groupe": "Solo",
        "bio": "Souvent présenté comme le père de la rumba congolaise. Son titre « Marie-Louise », "
               "enregistré en 1948, a marqué toute une génération de musiciens.",
        "titres": ["Marie-Louise"],
    },
    {
        "nom": "Grand Kallé", "genres": ["rumba"], "annees": "1930 – 1983", "groupe": "African Jazz",
        "bio": "De son vrai nom Joseph Kabasele, il a fondé African Jazz et signé "
               "« Indépendance Cha Cha », devenu l’hymne des indépendances africaines en 1960.",
        "titres": ["Indépendance Cha Cha"],
    },
    {
        "nom": "Franco Luambo", "genres": ["rumba"], "annees": "1938 – 1989", "groupe": "TPOK Jazz",
        "bio": "Guitariste et chef d’orchestre du TPOK Jazz, surnommé « le Sorcier de la guitare ». "
               "Il a dominé la scène congolaise pendant plus de trente ans.",
        "titres": ["Mario", "Attention na SIDA"],
    },
    {
        "nom": "Tabu Ley Rochereau", "genres": ["rumba", "soukous"], "annees": "1937 – 2013", "groupe": "African Fiesta",
        "bio": "Voix légendaire et compositeur prolifique. Il a modernisé la rumba avec de nouveaux "
               "arrangements et a fait connaître le style congolais à l’international.",
        "titres": ["Sarah"],
    },
    {
        "nom": "Papa Wemba", "genres": ["soukous"], "annees": "1949 – 2016", "groupe": "Zaïko Langa Langa, Viva La Musica",
        "bio": "Cofondateur de Zaïko Langa Langa puis chef de Viva La Musica. Roi de la sape, "
               "il a imposé une élégance qui a marqué la jeunesse de Kinshasa.",
        "titres": ["Maria Valencia", "Yolele"],
    },
    {
        "nom": "Zaïko Langa Langa", "genres": ["soukous"], "annees": "Depuis 1969", "groupe": "Groupe",
        "bio": "Orchestre né à Kinshasa en 1969. Il a lancé une vague de jeunes musiciens "
               "et a réinventé la façon de danser la rumba.",
        "titres": ["Nkolo Boyi"],
    },
    {
        "nom": "Mbilia Bel", "genres": ["rumba", "soukous"], "annees": "Née en 1959", "groupe": "Solo",
        "bio": "Chanteuse devenue la reine de la rumba. Sa collaboration avec Tabu Ley "
               "a produit plusieurs succès dans les années 1980.",
        "titres": ["Nakei Nairobi"],
    },
    {
        "nom": "Koffi Olomidé", "genres": ["soukous", "ndombolo"], "annees": "Né en 1956", "groupe": "Quartier Latin",
        "bio": "Auteur-compositeur et chef du groupe Quartier Latin. Il est l’une des figures "
               "les plus connues de la musique congolaise moderne.",
        "titres": ["Loi"],
    },
    {
        "nom": "Werrason", "genres": ["ndombolo"], "annees": "Né en 1965", "groupe": "Wenge Musica Maison Mère",
        "bio": "Chef de Wenge Musica Maison Mère, connu pour ses concerts spectaculaires "
               "et son énergie sur scène.",
        "titres": [],
    },
    {
        "nom": "Fally Ipupa", "genres": ["ndombolo", "afro-moderne"], "annees": "Né en 1977", "groupe": "Solo, ex-Quartier Latin",
        "bio": "Passé par Quartier Latin avant de partir en solo. Il mêle rumba, R&B et "
               "afropop et remplit des salles dans toute l’Afrique et en Europe.",
        "titres": ["Eloko Oyo"],
    },
    {
        "nom": "Innoss’B", "genres": ["afro-moderne"], "annees": "Né en 1996", "groupe": "Solo",
        "bio": "Chanteur et danseur originaire de Goma, représentant de la nouvelle vague "
               "congolaise qui s’exporte grâce aux réseaux sociaux.",
        "titres": ["Yo Pe"],
    },
]


def slugify(texte):
    texte = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", texte.lower()).strip("-")


for a in ARTISTES:
    a["slug"] = slugify(a["nom"])

PAR_SLUG = {a["slug"]: a for a in ARTISTES}

# ----------------------------------------------------------------------
# LECTEUR DE MUSIQUE
# Option 1 : mets un fichier audio dans  static/musique/  nommé
#            <slug-artiste>-<slug-titre>.mp3   (ex : franco-luambo-mario.mp3)
# Option 2 : colle l'ID d'une vidéo YouTube ci-dessous (la partie après v=)
#            clé = "<slug-artiste>-<slug-titre>"
# Sinon, un lien de recherche YouTube est affiché.
# ----------------------------------------------------------------------
YOUTUBE = {
    # "franco-luambo-mario": "XXXXXXXXXXX",
}
DOSSIER_MUSIQUE = os.path.join(app.static_folder or "static", "musique")
EXTENSIONS = ("mp3", "ogg", "m4a", "wav")


def morceaux(a):
    liste = []
    for t in a["titres"]:
        cle = f"{a['slug']}-{slugify(t)}"
        m = {"titre": t, "audio": None, "youtube": YOUTUBE.get(cle),
             "recherche": "https://www.youtube.com/results?search_query=" + quote_plus(f"{a['nom']} {t}"),
             "fichier": f"{cle}.mp3"}
        for ext in EXTENSIONS:
            if os.path.exists(os.path.join(DOSSIER_MUSIQUE, f"{cle}.{ext}")):
                m["audio"] = f"musique/{cle}.{ext}"
                break
        liste.append(m)
    return liste

# ----------------------------------------------------------------------
# PAGES (HTML)
# ----------------------------------------------------------------------
BASE = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{% block titre %}Mboka Music{% endblock %} – musiques du Congo</title>
<meta name="description" content="Rumba, soukous, ndombolo : les artistes et les morceaux de la musique congolaise (RDC).">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:wght@600;800&family=Figtree:wght@400;600&display=swap" rel="stylesheet">
<style>
:root{
  --ciel:#1AA3E8; --nuit:#0C1B2A; --soleil:#FFD21F; --rouge:#D7263D; --papier:#F4F7F9; --gris:#51606E;
  --titre:'Bricolage Grotesque','Arial Black',system-ui,sans-serif;
  --texte:'Figtree',system-ui,-apple-system,'Segoe UI',sans-serif;
}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;font-family:var(--texte);font-size:1.0625rem;line-height:1.6;color:var(--nuit);background:var(--papier)}
a{color:inherit}
:focus-visible{outline:3px solid var(--rouge);outline-offset:3px}
.wrap{max-width:1040px;margin:0 auto;padding:0 20px}
h1,h2,h3{font-family:var(--titre);line-height:1.05;margin:0}
header.site{background:var(--nuit);color:#fff}
header.site .wrap{display:flex;align-items:center;justify-content:space-between;gap:16px;padding-top:14px;padding-bottom:14px;flex-wrap:wrap}
.logo{font-family:var(--titre);font-weight:800;font-size:1.35rem;text-decoration:none}
.logo span{color:var(--soleil)}
nav a{margin-left:18px;text-decoration:none;font-weight:600}
nav a:hover{color:var(--soleil)}
.bande{height:8px;background:linear-gradient(90deg,var(--ciel) 0 60%,var(--soleil) 60% 80%,var(--rouge) 80%)}

.hero{background:var(--ciel);padding:56px 0 64px;overflow:hidden}
.hero .wrap{display:grid;grid-template-columns:1.3fr 1fr;gap:32px;align-items:center}
.hero h1{font-size:clamp(2.4rem,7vw,4.6rem);font-weight:800;letter-spacing:-.02em}
.hero p{font-size:1.2rem;max-width:34ch;margin:18px 0 26px}
.btn{display:inline-block;background:var(--nuit);color:#fff;padding:13px 22px;border-radius:999px;font-weight:600;text-decoration:none}
.btn:hover{background:var(--rouge)}
.vinyle{width:min(100%,340px);aspect-ratio:1;border-radius:50%;justify-self:center;
  background:
   radial-gradient(circle,var(--rouge) 0 9%,var(--nuit) 9.5% 11%,transparent 11.5%),
   radial-gradient(circle,var(--soleil) 0 27%,transparent 27.5%),
   repeating-radial-gradient(circle,#17293b 0 3px,#0C1B2A 3px 7px);
  box-shadow:0 18px 40px rgba(12,27,42,.35);animation:tourne 14s linear infinite}
@keyframes tourne{to{transform:rotate(360deg)}}
@media (prefers-reduced-motion:reduce){.vinyle{animation:none}}

section{padding:48px 0}
section h2{font-size:clamp(1.8rem,4vw,2.5rem);margin-bottom:22px}
.unesco{background:var(--soleil)}
.unesco p{max-width:62ch;margin:0;font-size:1.15rem}

.liste{list-style:none;margin:0;padding:0;border-top:2px solid var(--nuit)}
.liste li{border-bottom:1px solid #c9d3da}
.ligne{display:grid;grid-template-columns:1fr auto;gap:6px 16px;padding:16px 4px;text-decoration:none;align-items:center}
.ligne:hover{background:#fff}
.ligne strong{font-family:var(--titre);font-size:1.35rem}
.ligne small{color:var(--gris);font-size:.95rem}
.etiquettes{display:flex;gap:6px;flex-wrap:wrap}
.tag{background:var(--nuit);color:#fff;border-radius:999px;padding:2px 11px;font-size:.85rem}
.tag.clair{background:#fff;color:var(--nuit);border:1px solid var(--nuit)}

.genres{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:28px}
.genres h3{font-size:1.5rem;margin-bottom:8px;border-top:6px solid var(--rouge);padding-top:12px}
.genres p{margin:0 0 8px;color:var(--gris)}

form.filtre{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:24px}
form.filtre input,form.filtre select{font:inherit;padding:11px 14px;border:2px solid var(--nuit);border-radius:10px;background:#fff;min-width:0}
form.filtre input{flex:1 1 220px}
form.filtre button{font:inherit;font-weight:600;padding:11px 22px;border:0;border-radius:10px;background:var(--nuit);color:#fff;cursor:pointer}
form.filtre button:hover{background:var(--rouge)}
.vide{padding:24px;background:#fff;border-radius:10px}

.fiche h1{font-size:clamp(2.2rem,6vw,3.8rem);margin-bottom:10px}
.fiche .meta{color:var(--gris);margin:0 0 18px}
.fiche p.bio{max-width:62ch;font-size:1.15rem}
.fiche h2{font-size:1.5rem;margin:32px 0 12px}
.retour{display:inline-block;margin-bottom:20px;font-weight:600}
.morceau{padding:16px 4px;display:grid;gap:10px}
.morceau strong{font-family:var(--titre);font-size:1.35rem}
.morceau audio{width:100%;max-width:560px}
.morceau small{color:var(--gris)}
.video{position:relative;max-width:560px;aspect-ratio:16/9}
.video iframe{position:absolute;inset:0;width:100%;height:100%;border:0;border-radius:10px}

footer{background:var(--nuit);color:#cfd8df;padding:32px 0;font-size:.95rem}
footer a{color:var(--soleil)}

@media (max-width:760px){
  .hero .wrap{grid-template-columns:1fr}
  .vinyle{width:200px;order:-1}
  nav a:first-child{margin-left:0}
}
</style>
</head>
<body>
<header class="site">
  <div class="wrap">
    <a class="logo" href="{{ url_for('accueil') }}">Mboka<span>Music</span></a>
    <nav>
      <a href="{{ url_for('artistes') }}">Artistes</a>
      <a href="{{ url_for('genres') }}">Genres</a>
    </nav>
  </div>
</header>
<div class="bande"></div>
<main>{% block contenu %}{% endblock %}</main>
<footer>
  <div class="wrap">
    Mboka Music, la musique de la RDC. « Mboka » veut dire « pays » en lingala.
    Les écoutes se font sur YouTube : ce site n’héberge aucune musique.
  </div>
</footer>
</body>
</html>"""

LIGNE = """<li>
<a class="ligne" href="{{ url_for('artiste', slug=a.slug) }}">
  <span><strong>{{ a.nom }}</strong><br><small>{{ a.groupe }} · {{ a.annees }}</small></span>
  <span class="etiquettes">{% for g in a.genres %}<span class="tag">{{ genres[g].nom }}</span>{% endfor %}</span>
</a>
</li>"""

ACCUEIL = """{% extends "base.html" %}
{% block contenu %}
<div class="hero"><div class="wrap">
  <div>
    <h1>Du fleuve Congo à toutes les pistes de danse</h1>
    <p>Rumba, soukous, ndombolo : les artistes et les morceaux qui ont fait danser l’Afrique.</p>
    <a class="btn" href="{{ url_for('artistes') }}">Découvrir les artistes</a>
  </div>
  <div class="vinyle" role="img" aria-label="Disque vinyle jaune"></div>
</div></div>

<section class="unesco"><div class="wrap">
  <p>En 2021, l’UNESCO a inscrit la rumba congolaise au patrimoine culturel immatériel de l’humanité,
  une reconnaissance partagée entre la RDC et la République du Congo.</p>
</div></section>

<section><div class="wrap">
  <h2>Les grands styles</h2>
  <div class="genres">
    {% for slug, g in genres.items() %}
    <div>
      <h3>{{ g.nom }}</h3>
      <p>{{ g.texte }}</p>
      <a href="{{ url_for('artistes', genre=slug) }}">Voir les artistes</a>
    </div>
    {% endfor %}
  </div>
</div></section>

<section><div class="wrap">
  <h2>Des légendes aux nouvelles voix</h2>
  <ul class="liste">
    {% for a in artistes[:6] %}{% include "_ligne.html" %}{% endfor %}
  </ul>
  <p style="margin-top:22px"><a class="btn" href="{{ url_for('artistes') }}">Tous les artistes</a></p>
</div></section>
{% endblock %}"""

ARTISTES_PAGE = """{% extends "base.html" %}
{% block titre %}Artistes{% endblock %}
{% block contenu %}
<section><div class="wrap">
  <h2>Les artistes</h2>
  <form class="filtre" method="get" action="{{ url_for('artistes') }}">
    <input type="search" name="q" value="{{ q }}" placeholder="Chercher un artiste ou un groupe" aria-label="Chercher">
    <select name="genre" aria-label="Genre">
      <option value="">Tous les genres</option>
      {% for slug, g in genres.items() %}
      <option value="{{ slug }}" {% if slug == genre %}selected{% endif %}>{{ g.nom }}</option>
      {% endfor %}
    </select>
    <button type="submit">Chercher</button>
  </form>
  {% if artistes %}
  <ul class="liste">{% for a in artistes %}{% include "_ligne.html" %}{% endfor %}</ul>
  {% else %}
  <p class="vide">Aucun artiste trouvé. Essaie un autre nom ou retire le filtre de genre.</p>
  {% endif %}
</div></section>
{% endblock %}"""

ARTISTE_PAGE = """{% extends "base.html" %}
{% block titre %}{{ a.nom }}{% endblock %}
{% block contenu %}
<section class="fiche"><div class="wrap">
  <a class="retour" href="{{ url_for('artistes') }}">Retour aux artistes</a>
  <h1>{{ a.nom }}</h1>
  <p class="meta">{{ a.groupe }} · {{ a.annees }}</p>
  <div class="etiquettes">
    {% for g in a.genres %}<a class="tag clair" href="{{ url_for('artistes', genre=g) }}" style="text-decoration:none">{{ genres[g].nom }}</a>{% endfor %}
  </div>
  <p class="bio" style="margin-top:22px">{{ a.bio }}</p>
  {% if morceaux %}
  <h2>Morceaux à écouter</h2>
  <ul class="liste">
    {% for m in morceaux %}
    <li class="morceau">
      <strong>{{ m.titre }}</strong>
      {% if m.audio %}
        <audio controls preload="none" src="{{ url_for('static', filename=m.audio) }}">Ton navigateur ne lit pas l’audio.</audio>
      {% elif m.youtube %}
        <div class="video"><iframe src="https://www.youtube-nocookie.com/embed/{{ m.youtube }}" title="{{ m.titre }}"
          allow="encrypted-media; picture-in-picture" allowfullscreen loading="lazy"></iframe></div>
      {% else %}
        <small>Pas encore de fichier. Ajoute <code>static/musique/{{ m.fichier }}</code> ou un ID YouTube.
        <a href="{{ m.recherche }}" target="_blank" rel="noopener">Chercher sur YouTube</a></small>
      {% endif %}
    </li>
    {% endfor %}
  </ul>
  {% endif %}
</div></section>
{% endblock %}"""

GENRES_PAGE = """{% extends "base.html" %}
{% block titre %}Genres{% endblock %}
{% block contenu %}
<section><div class="wrap">
  <h2>Les genres musicaux</h2>
  <div class="genres">
    {% for slug, g in genres.items() %}
    <div>
      <h3>{{ g.nom }}</h3>
      <p>{{ g.texte }}</p>
      <a href="{{ url_for('artistes', genre=slug) }}">Voir les artistes</a>
    </div>
    {% endfor %}
  </div>
</div></section>
{% endblock %}"""

NON_TROUVE = """{% extends "base.html" %}
{% block contenu %}
<section><div class="wrap">
  <h2>Page introuvable</h2>
  <p>Cette page n’existe pas. <a href="{{ url_for('accueil') }}">Retour à l’accueil</a>.</p>
</div></section>
{% endblock %}"""

app.jinja_loader = DictLoader({
    "base.html": BASE,
    "_ligne.html": LIGNE,
    "accueil.html": ACCUEIL,
    "artistes.html": ARTISTES_PAGE,
    "artiste.html": ARTISTE_PAGE,
    "genres.html": GENRES_PAGE,
    "404.html": NON_TROUVE,
})


# ----------------------------------------------------------------------
# ROUTES
# ----------------------------------------------------------------------
@app.route("/")
def accueil():
    return render_template("accueil.html", artistes=ARTISTES, genres=GENRES)


@app.route("/artistes")
def artistes():
    q = request.args.get("q", "").strip()
    genre = request.args.get("genre", "").strip()
    resultat = ARTISTES
    if genre in GENRES:
        resultat = [a for a in resultat if genre in a["genres"]]
    else:
        genre = ""
    if q:
        cle = slugify(q)
        resultat = [a for a in resultat if cle in slugify(a["nom"] + " " + a["groupe"])]
    return render_template("artistes.html", artistes=resultat, genres=GENRES, q=q, genre=genre)


@app.route("/artiste/<slug>")
def artiste(slug):
    a = PAR_SLUG.get(slug)
    if not a:
        abort(404)
    return render_template("artiste.html", a=a, genres=GENRES, morceaux=morceaux(a))


@app.route("/genres")
def genres():
    return render_template("genres.html", genres=GENRES)


@app.route("/api/artistes")
def api_artistes():
    return jsonify([{k: a[k] for k in ("nom", "slug", "genres", "annees", "groupe", "titres")} for a in ARTISTES])


@app.errorhandler(404)
def non_trouve(_):
    return render_template("404.html"), 404


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
