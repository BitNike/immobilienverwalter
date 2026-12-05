"""Flask-App, Datenbank-Helfer, Anmeldung, Rechte und Template-Filter."""
import os
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from functools import wraps

from flask import Flask, abort, flash, g, redirect, request, session, url_for
from flask.sessions import SecureCookieSessionInterface
from itsdangerous import BadSignature
from markupsafe import Markup, escape

import db
from calc import SCHLUESSEL, de_monate, de_num, parse_date
from icons import ICONS

VERSION = "0.39.0"
NAME = "Immobilienverwalter"
URL = "https://github.com/BitNike/immobilienverwalter"  # Projektseite (Fußzeile des Briefs, Seite „Über“)
ENTWICKLER = "Sascha Benecke"
LIZENZ = "AGPL-3.0"
SPENDEN_URL = "https://www.paypal.com/paypalme/saschabenecke"

app = Flask(__name__)


def _secret_key():
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    pfad = os.path.join(db.DATA_DIR, "secret_key")
    os.makedirs(db.DATA_DIR, exist_ok=True)
    if not os.path.exists(pfad):
        with open(pfad, "w") as f:
            f.write(secrets.token_hex(32))
    with open(pfad) as f:
        return f.read().strip()


# Wie lange man ohne Aktivität angemeldet bleibt (Profil → Sicherheit), je Benutzer. 0 = bis der Browser geschlossen
# wird (spätestens nach einem Tag ohne Nutzung, weil Browser solche Cookies beim Wiederherstellen oft behalten).
ANGEMELDET_BLEIBEN = {0: "bis der Browser geschlossen wird", 1: "1 Tag", 7: "1 Woche", 30: "30 Tage (Standard)",
                      90: "3 Monate", 180: "6 Monate", 365: "1 Jahr"}
SITZUNG_MAX_TAGE = 365


class Sitzung(SecureCookieSessionInterface):
    """Sitzungs-Cookie mit Laufzeit je Sitzung (`_tage`): Der Cookie läuft so viele Tage nach dem letzten Seitenaufruf
    ab, und der Server prüft das zusätzlich am Zeitstempel der Signatur."""

    def open_session(self, app, request):
        s = self.get_signing_serializer(app)
        if s is None:
            return None
        wert = request.cookies.get(self.get_cookie_name(app))
        if not wert:
            return self.session_class()
        try:
            daten, zeit = s.loads(wert, max_age=SITZUNG_MAX_TAGE * 86400, return_timestamp=True)
        except BadSignature:
            return self.session_class()
        tage = daten.get("_tage", 30) or 1
        if datetime.now(timezone.utc) - zeit > timedelta(days=tage):
            return self.session_class()
        return self.session_class(daten)

    def get_expiration_time(self, app, session):
        if session.permanent:
            return datetime.now(timezone.utc) + timedelta(days=session.get("_tage", 30) or 1)
        return None


app.session_interface = Sitzung()
app.config.update(
    SECRET_KEY=_secret_key(),
    MAX_CONTENT_LENGTH=30 * 1024 * 1024,
    SESSION_COOKIE_SAMESITE="Lax",
    # Eigener Name statt „session“: Cookies gelten je Rechner, nicht je Port – eine andere Flask-App unter derselben
    # Adresse (z. B. 192.168.x.x:8080) würde sonst die Anmeldung überschreiben.
    SESSION_COOKIE_NAME="immobilienverwalter",
    PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * SITZUNG_MAX_TAGE,
)
app.teardown_appcontext(db.close_db)
db.init_db()

OHNE_ZUGANG = "ohne_zugang"
ROLLEN = {
    OHNE_ZUGANG: "Ohne Zugang",
    "admin": "Administrator",
    "vermieter_plus": "Vermieter + (darf Zahlen eintragen)",
    "vermieter": "Vermieter (nur lesen)",
}
ZAEHLERARTEN = {"wasser": "Wasser", "strom": "Strom", "gas": "Gas", "waerme": "Wärme"}
EINHEITEN = {"wasser": "m³", "strom": "kWh", "gas": "m³", "waerme": "kWh"}
BEREICHE = {"mieter": "Mieter (Nebenkosten)", "vermieter": "Vermieter (z. B. Steuer)", "mieterordner": "Mieterordner"}


# ---------- Datenbank ----------

def rows(sql, args=()):
    return [dict(r) for r in db.get_db().execute(sql, args).fetchall()]


def one(sql, args=()):
    r = db.get_db().execute(sql, args).fetchone()
    return dict(r) if r else None


def row(sql, args=()):
    r = one(sql, args)
    if r is None:
        abort(404)
    return r


def exe(sql, args=()):
    con = db.get_db()
    cur = con.execute(sql, args)
    con.commit()
    return cur.lastrowid


def einstellung(schluessel, standard=""):
    r = one("SELECT wert FROM einstellung WHERE schluessel = ?", (schluessel,))
    return r["wert"] if r and r["wert"] is not None else standard


def einstellung_setzen(schluessel, wert):
    exe("INSERT INTO einstellung (schluessel, wert) VALUES (?, ?) "
        "ON CONFLICT(schluessel) DO UPDATE SET wert = excluded.wert", (schluessel, wert))


# ---------- Anmeldung & Rechte ----------

OFFEN = {"login", "login_zweifaktor", "einrichtung", "passwort_vergessen", "passwort_setzen", "static", "logo_datei"}


@app.get("/health")
def gesundheit():
    """Für den Docker-Healthcheck: antwortet ohne Anmeldung, wenn App und Datenbank erreichbar sind."""
    one("SELECT 1 AS ok")
    return {"status": "ok", "version": VERSION}


# ---------- Schutz gegen untergeschobene Formulare (CSRF) ----------
# Jede Sitzung bekommt ein Geheimnis; after_request setzt es als verstecktes Feld in jedes POST-Formular,
# before_request weist POSTs ohne passendes Feld ab. NK_CSRF=aus schaltet das ab (Tests).
CSRF_AKTIV = os.environ.get("NK_CSRF", "an") != "aus"
_POST_FORM = re.compile(r"<form\b[^>]*\bmethod=[\"']?post\b[^>]*>", re.I)


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_urlsafe(32)
    return session["_csrf"]


@app.before_request
def csrf_pruefen():
    if not CSRF_AKTIV or request.method != "POST":
        return None
    gesendet = request.form.get("_csrf") or request.headers.get("X-CSRF-Token") or ""
    if session.get("_csrf") and secrets.compare_digest(gesendet, session["_csrf"]):
        return None
    flash("Die Seite war zu lange geöffnet oder das Formular kam von außerhalb. Bitte noch einmal absenden.", "fehler")
    ziel = request.referrer if request.referrer and request.referrer.startswith(request.host_url) else url_for("start")
    return redirect(ziel)


@app.after_request
def csrf_einsetzen(antwort):
    if CSRF_AKTIV and antwort.mimetype == "text/html" and not antwort.direct_passthrough:
        html = antwort.get_data(as_text=True)
        if _POST_FORM.search(html):
            feld = f'<input type="hidden" name="_csrf" value="{csrf_token()}">'
            antwort.set_data(_POST_FORM.sub(lambda m: m.group(0) + feld, html))
    antwort.headers.setdefault("X-Content-Type-Options", "nosniff")
    antwort.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    antwort.headers.setdefault("Referrer-Policy", "same-origin")
    return antwort


@app.before_request
def anmeldung_pruefen():
    g.user = None
    if request.endpoint in ("static", "gesundheit"):
        return None
    if not one("SELECT id FROM benutzer LIMIT 1"):
        return None if request.endpoint in ("einrichtung", "logo_datei") else redirect(url_for("einrichtung"))
    if session.get("uid"):
        g.user = one("SELECT * FROM benutzer WHERE id = ?", (session["uid"],))
        if g.user and g.user["rolle"] == OHNE_ZUGANG:  # Zugang wurde entzogen
            g.user = None
            session.clear()
    if g.user is None and request.endpoint not in OFFEN:
        return redirect(url_for("login", next=request.full_path if request.method == "GET" else None))
    return None


def anmelden(uid):
    """Neue Sitzung für den Benutzer, mit seiner Einstellung „Angemeldet bleiben“."""
    b = one("SELECT angemeldet_tage FROM benutzer WHERE id = ?", (uid,))
    tage = b["angemeldet_tage"] if b and b["angemeldet_tage"] in ANGEMELDET_BLEIBEN else 30
    session.clear()
    session["uid"] = uid
    session["_tage"] = tage
    session.permanent = tage > 0


def ist_admin():
    return bool(g.user) and g.user["rolle"] == "admin"


def admin_noetig(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if not ist_admin():
            abort(403)
        return f(*a, **kw)
    return wrapper


def sichtbare_immobilien(archiv=False):
    if ist_admin():
        return rows("SELECT * FROM immobilie WHERE archiviert = ? ORDER BY name COLLATE NATUERLICH", (int(archiv),))
    return rows("SELECT DISTINCT i.* FROM immobilie i JOIN wohnung w ON w.immobilie_id = i.id "
                "WHERE w.eigentuemer_id = ? AND i.archiviert = ? ORDER BY i.name COLLATE NATUERLICH", (g.user["id"], int(archiv)))


def immobilie_laden(iid):
    i = row("SELECT * FROM immobilie WHERE id = ?", (iid,))
    if not ist_admin() and not one("SELECT 1 FROM wohnung WHERE immobilie_id = ? AND eigentuemer_id = ?",
                                   (iid, g.user["id"])):
        abort(403)
    return i


def wohnungen_der_immobilie(iid):
    sql = "SELECT * FROM wohnung WHERE immobilie_id = ?"
    args = [iid]
    if not ist_admin():
        sql += " AND eigentuemer_id = ?"
        args.append(g.user["id"])
    return rows(sql + " ORDER BY bezeichnung COLLATE NATUERLICH", args)


def wohnung_sichtbar(w):
    return ist_admin() or w["eigentuemer_id"] == g.user["id"]


def wohnung_bearbeitbar(w):
    return ist_admin() or (w["eigentuemer_id"] == g.user["id"] and g.user["rolle"] == "vermieter_plus")


def wohnung_laden(wid, bearbeiten=False):
    w = row("SELECT * FROM wohnung WHERE id = ?", (wid,))
    if not wohnung_sichtbar(w) or (bearbeiten and not wohnung_bearbeitbar(w)):
        abort(403)
    return w


def jahr():
    """Ausgewähltes Abrechnungsjahr (über ?jahr= umschaltbar, in der Sitzung gemerkt)."""
    j = request.args.get("jahr", type=int)
    if j and 1990 <= j <= 2200:
        session["jahr"] = j
    return session.get("jahr") or date.today().year - 1


def zurueck(standard="/"):
    return redirect(request.form.get("next") or request.referrer or standard)


@app.errorhandler(ValueError)
def eingabefehler(e):
    flash(f"Bitte Eingabe prüfen: {e}", "fehler")
    return zurueck()


@app.errorhandler(413)
def zu_gross(_e):
    flash("Die Datei ist zu groß.", "fehler")
    return zurueck()


# ---------- Templates ----------

@app.template_filter("eur")
def f_eur(v):
    return f"{de_num(v or 0)} €"


@app.template_filter("num")
def f_num(v, stellen=2):
    return de_num(v or 0, stellen)


@app.template_filter("monate")
def f_monate(v):
    return de_monate(v or 0)


@app.template_filter("markieren")
def f_markieren(text, q):
    """Text mit dem Suchbegriff als <mark> (Groß-/Kleinschreibung egal); alles andere bleibt maskiert."""
    text, q = str(text or ""), (q or "").strip()
    if not q:
        return text
    teile = re.split(f"({re.escape(q)})", text, flags=re.IGNORECASE)
    return Markup("".join(f"<mark>{escape(t)}</mark>" if i % 2 else str(escape(t)) for i, t in enumerate(teile)))


@app.template_filter("vorschau")
def f_vorschau(mime):
    """Attribut für die Vorschau beim Überfahren eines Dokument-Links (PDF oder Bild), sonst nichts."""
    art = "pdf" if mime == "application/pdf" else "bild" if (mime or "").startswith("image/") else ""
    return Markup(f' data-vorschau="{art}"') if art else ""


@app.template_filter("datum")
def f_datum(v, kurz=False):
    d = parse_date(v) if v else None
    return d.strftime("%d.%m.%y" if kurz else "%d.%m.%Y") if d else ""


def person_name(b):
    benutzername = b.get("benutzername", "")
    return " ".join(x for x in (b.get("vorname"), b.get("name")) if x) or \
        ("" if benutzername.startswith("~") else benutzername)


def ablage_kategorien():
    """{schluessel: name} der Ablage-Kategorien in der gepflegten Reihenfolge."""
    return {r["schluessel"]: r["name"] for r in
            rows("SELECT * FROM ablage_kategorie ORDER BY sortierung, name COLLATE NATUERLICH")}


def ablage_kategorie_anlegen(name):
    """Neue Kategorie anlegen bzw. eine gleichnamige wiederverwenden; gibt den Schlüssel zurück."""
    name = " ".join(name.split())
    if not name:
        raise ValueError("Bitte einen Namen für die neue Kategorie angeben.")
    vorhanden = one("SELECT schluessel FROM ablage_kategorie WHERE name = ? COLLATE NOCASE", (name,))
    if vorhanden:
        return vorhanden["schluessel"]
    schluessel = "k" + secrets.token_hex(4)
    sortierung = (one("SELECT MAX(sortierung) AS m FROM ablage_kategorie WHERE schluessel <> 'sonstiges'")["m"] or 0) + 5
    exe("INSERT INTO ablage_kategorie (schluessel, name, sortierung) VALUES (?, ?, ?)", (schluessel, name, sortierung))
    return schluessel


def eigentuemer_anlegen(vals):
    """Eigentümer ohne Zugang: nur Kontaktdaten. Platzhalter-Benutzername (~…) und leeres Passwort,
    Anmeldung und „Passwort vergessen“ sind für diese Gruppe gesperrt."""
    if not (vals.get("vorname") or vals.get("name")):
        raise ValueError("Bitte mindestens den Namen des Eigentümers angeben.")
    return exe(f"INSERT INTO benutzer (benutzername, passwort_hash, rolle, {', '.join(vals)}) "
               f"VALUES (?, '', ?, {', '.join('?' * len(vals))})",
               ["~" + secrets.token_hex(8), OHNE_ZUGANG, *vals.values()])


app.jinja_env.globals.update(ANGEMELDET_BLEIBEN=ANGEMELDET_BLEIBEN,
    ICONS=ICONS, ROLLEN=ROLLEN, SCHLUESSEL=SCHLUESSEL, ZAEHLERARTEN=ZAEHLERARTEN, EINHEITEN=EINHEITEN, BEREICHE=BEREICHE,
    ablage_kategorien=lambda: ablage_kategorien(),
    person_name=person_name, NAME=NAME, LIZENZ=LIZENZ, PROJEKT_URL=URL,
)


@app.context_processor
def kontext():
    if not g.get("user"):
        return {"user": None, "ist_admin": False, "logo": logo_info(), "version": VERSION}
    return {
        "user": g.user, "ist_admin": ist_admin(), "logo": logo_info(), "version": VERSION,
        "sidebar_immobilien": sichtbare_immobilien(), "archiv_anzahl": len(sichtbare_immobilien(archiv=True)),
        "jahr": jahr(),
        "update": _update_hinweis() if ist_admin() else None,
    }


def _update_hinweis():
    import update  # erst hier: update.py importiert core
    return update.neue_version()


def logo_info():
    return {"typ": einstellung("logo_typ", "standard"), "text": einstellung("logo_text", "Immobilienverwalter"),
            "version": einstellung("logo_version", "0")}
