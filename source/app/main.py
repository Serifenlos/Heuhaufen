"""Weboberfläche von Heuhaufen."""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote, urlencode

from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates

from . import auth, config, db, details, images, kategorien, market, netz, notify, signed, util, wieder
from .plattformen import liste as plattformen
from .plattformen.basis import PURPOSES, RESULT_STEPS, PlatformError, result_limit
from .watcher import Watcher
from .web import App

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("heuhaufen")

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
watcher = Watcher()


@asynccontextmanager
async def lifespan(_app: App):
    db.init()
    auth.ensure_admin()
    db.adopt_owner_data()   # alles, was noch keinem Konto gehört, dem Admin geben
    wieder.adopt_existing()  # schon ausgeblendete Angebote für die Erkennung von Neueinstellungen vormerken
    plattformen.adopt_from_environment(dict(os.environ), log)
    watcher.start()
    log.info("Heuhaufen %s läuft.", config.APP_VERSION)
    log.info("Angaben eines Reverse Proxys (X-Forwarded-For, X-Forwarded-Proto) gelten von: %s",
             netz.TrustedProxy(None).describe())
    yield
    await watcher.stop()
    await images.close()


app = App(lifespan=lifespan)


class Assets(StaticFiles):
    """Dateien aus static/. Mit Versionskennung in der Adresse (?v=…, siehe asset()) behält der Browser sie ein
    Jahr, ohne nachzufragen: Ändert sich die Datei, ändert sich die Adresse. Ohne Kennung fragt er jedes Mal
    nach und bekommt bei Gleichstand nur „unverändert“ (304)."""

    def file_response(self, full_path, stat_result, scope, status_code: int = 200) -> Response:
        resp = super().file_response(full_path, stat_result, scope, status_code)
        versioned = any(part.startswith(b"v=") for part in scope.get("query_string", b"").split(b"&"))
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable" if versioned else "no-cache"
        return resp


app.mount("/static", Assets(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")

_asset_versions: dict[str, tuple[float, str]] = {}


def asset(path: str) -> str:
    """Adresse einer Datei aus static/ mit Versionskennung, z. B. /static/css/app.css?v=3f2a9c1e0b.
    Ändert sich die Datei (neuer CodeKit-Build), ändert sich die Kennung und der Browser lädt sie neu."""
    file = STATIC_DIR / path
    try:
        mtime = file.stat().st_mtime
    except OSError:
        return f"/static/{path}"
    cached = _asset_versions.get(path)
    if not cached or cached[0] != mtime:
        cached = (mtime, hashlib.sha256(file.read_bytes()).hexdigest()[:10])
        _asset_versions[path] = cached
    return f"/static/{path}?v={cached[1]}"


def image_url(v: dict, small: bool = True) -> str | None:
    """Adresse des Artikelbildes im eigenen Bild-Cache (siehe images.py), auf den Seiten klein (300 px WebP)."""
    return images.url(v.get("search_id"), v.get("item_id"), v.get("image"), small=small)


def gallery_url(v: dict) -> str:
    """Bilder eines Angebots für die Galerie (Klick aufs Vorschaubild, siehe app.js)."""
    return f"/galerie/{v['search_id']}/{quote(str(v['item_id']), safe='')}"


templates.env.globals.update(
    eur=util.eur, countdown=util.countdown, end_clock=util.end_clock, local_time=util.local_time, ago=util.ago, date_time=util.date_time,
    gauge=util.gauge, asset=asset, image_url=image_url, gallery_url=gallery_url, app_name=config.APP_NAME,
    category_trail=kategorien.trail,
    app_version=config.APP_VERSION, repo_url=config.REPO_URL,
)

MESSAGES = {
    "saved": "Gespeichert.",
    "created": "Gesuch angelegt. Die erste Suche startet gleich.",
    "updated": "Änderungen gespeichert. Die Suche startet gleich neu.",
    "deleted": "Gesuch gelöscht.",
    "paused": "Gesuch pausiert.",
    "resumed": "Gesuch läuft wieder.",
    "run": "Suche gestartet.",
    "ntfy_sent": "Testnachricht gesendet. Sie sollte gleich auf deinem Handy erscheinen.",
    "ntfy_failed": "Die Testnachricht ist nicht angekommen.",
    "password": "Passwort geändert. Alle anderen Geräte sind abgemeldet.",
    "2fa_on": "Die Zwei-Faktor-Anmeldung ist aktiv.",
    "2fa_off": "Die Zwei-Faktor-Anmeldung ist ausgeschaltet.",
    "sessions": "Alle anderen Geräte sind abgemeldet.",
    "checked": "Verbindung geprüft.",
    "credentials": "Zugangsdaten gespeichert.",
    "hidden": "Angebot ausgeblendet.",
    "market": "Gespeichert. Neue Vergleichsangebote holt Heuhaufen in den nächsten Minuten.",
    "display": "Gespeichert.",
    "unhidden": "Angebot wieder eingeblendet.",
    "kept": "Herz gesetzt: Heuhaufen meldet sich vor dem Ende, auch über dem Limit.",
    "unkept": "Herz entfernt.",
    "logout": "Du bist abgemeldet.",
    "email": "E-Mail-Adresse gespeichert.",
    "welcome": "Willkommen bei Heuhaufen! Trage zuerst deine eBay-Zugangsdaten ein.",
    "reset": "Neues Passwort gespeichert. Melde dich jetzt damit an.",
    "invite_revoked": "Einladung zurückgezogen.",
    "user_locked": "Konto gesperrt. Seine Gesuche ruhen, bis du es wieder entsperrst.",
    "user_unlocked": "Konto entsperrt.",
    "user_deleted": "Konto mit allen Gesuchen gelöscht.",
}

# Bilder kommen aus dem eigenen Cache; von den Plattformen nur, falls der Cache ein Bild nicht laden konnte
CSP = ("default-src 'self'; img-src 'self' data: " + " ".join(f"https://*{h}" for h in plattformen.image_hosts())
       + "; style-src 'self'; script-src 'self'; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
# /bild/ und /erinnern/ ohne Login: Sie ruft das Handy aus der Benachrichtigung auf. Geschützt durch die Signatur.
# /einladung/ und /zuruecksetzen/: Links vom Admin, geschützt durch das Geheimnis im Link (auth.create_token).
PUBLIC_PREFIXES = ("/login", "/static/", "/healthz", "/favicon", "/bild/", "/erinnern/", "/einladung/",
                   "/zuruecksetzen/")
# Seiten eines Gesuchs: nur für das Konto, dem es gehört. Das prüft jede Route selbst (own_search) und
# davor schon guard anhand des Pfads.
SEARCH_PATH = re.compile(r"^/(?:searches|galerie)/([0-9]{1,15})(?:/|$)")
# Was die Seite im Browser nicht braucht, darf sie dort auch nicht (Kamera, Mikrofon, Standort …)
PERMISSIONS = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"


# ---------------------------------------------------------------- Hilfen

class CsrfFailed(Exception):
    pass


def _secure_cookies(request: Request) -> bool:
    if config.COOKIE_SECURE in ("1", "true", "yes"):
        return True
    if config.COOKIE_SECURE in ("0", "false", "no"):
        return False
    return request.scope.get("scheme") == "https"   # über einen Reverse Proxy: siehe netz.TrustedProxy


def set_cookie(resp: Response, request: Request, key: str, value: str, max_age: int | None = None) -> None:
    resp.set_cookie(key, value, max_age=max_age, httponly=True, samesite="lax",
                    secure=_secure_cookies(request), path="/")


def _with_headers(resp: Response) -> Response:
    resp.headers.setdefault("Content-Security-Policy", CSP)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("Permissions-Policy", PERMISSIONS)
    resp.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if resp.headers.get("content-type", "").startswith("text/html"):
        resp.headers.setdefault("Cache-Control", "no-store")
    return resp


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unbekannt"


def safe_next(value: object) -> str:
    """Ziel nach der Anmeldung: nur ein Pfad dieser Seite. Steuerzeichen und Leerzeichen sind nicht erlaubt,
    weil Browser sie aus Adressen streichen („/<Tab>/boese.example“ würde zu „//boese.example“)."""
    if (isinstance(value, str) and value.startswith("/") and not value.startswith("//") and "\\" not in value
            and len(value) <= 500 and not any(ord(ch) <= 0x20 or ord(ch) == 0x7F for ch in value)):
        return value
    return "/"


def request_path(request: Request) -> str:
    """Der Pfad, nach dem auch die Routen ausgewählt werden. Bewusst nicht request.url.path: Der wird mit
    der Host-Kopfzeile zusammengesetzt, und die bestimmt, wer die Anfrage schickt."""
    return request.scope["path"]


# Seiten, die nach dem Absenden eines Formulars direkt erscheinen (Fehler, Einladungs-Link): beim Neuladen
# per Herunterziehen (app.js) stattdessen diese Seite holen, statt das Formular noch einmal zu senden
RELOAD_AFTER_POST = (("/settings/", "/settings"), ("/nutzer/", "/nutzer"))


def reload_url(request: Request) -> str:
    """Adresse für „Ziehen zum Neuladen“: dieselbe Seite ohne Hinweis (?ok=/?err=), nach einem Formular die
    Seite, zu der es gehört."""
    path = request_path(request)
    if request.method != "GET":
        return next((target for prefix, target in RELOAD_AFTER_POST if path.startswith(prefix)), path)
    query = urlencode([(k, v) for k, v in request.query_params.multi_items() if k not in ("ok", "err")])
    return path + (f"?{query}" if query else "")


def render(request: Request, name: str, status_code: int = 200, **ctx) -> HTMLResponse:
    sess = getattr(request.state, "session", None)
    ctx.setdefault("csrf", sess["csrf"] if sess else "")
    if ctx["csrf"]:   # jede Seite mit anders verpacktem Token (auth.mask_csrf), wegen gzip
        ctx["csrf"] = auth.mask_csrf(ctx["csrf"])
    ctx.setdefault("flash_ok", MESSAGES.get(request.query_params.get("ok", "")))
    ctx.setdefault("flash_err", MESSAGES.get(request.query_params.get("err", "")))
    ctx.setdefault("active", "")
    ctx["reload_url"] = reload_url(request)
    ctx["signed_in"] = sess is not None
    user = getattr(request.state, "user", None)
    ctx["is_admin"] = bool(user and user["role"] == "admin")
    if sess is not None:
        ctx.setdefault("prices_with_shipping", util.with_shipping(db.get_settings(sess["user_id"])))
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)


def not_found(request: Request) -> HTMLResponse:
    return render(request, "message.html", status_code=404, heading="Nicht gefunden",
                  text="Dieses Gesuch gibt es nicht mehr.", link="/", link_text="Zur Übersicht")


async def checked_form(request: Request):
    form = await request.form()
    sess = request.state.session
    if not sess or not auth.csrf_ok(form.get("csrf"), sess["csrf"]):
        raise CsrfFailed()
    return form


def current_user(request: Request) -> dict:
    return db.q1("SELECT * FROM users WHERE id = ?", (request.state.session["user_id"],))


def uid(request: Request) -> int:
    """Konto der angemeldeten Person."""
    return request.state.session["user_id"]


def own_search(request: Request, sid: int) -> dict | None:
    """Das Gesuch, wenn es dem angemeldeten Konto gehört, sonst None. Fremde Gesuche gibt es für ein Konto
    nicht: Jede Route eines Gesuchs holt es hierüber. (Gesuche ohne Konto stammen aus der Zeit vor den
    Konten und gehören dem Admin.)"""
    user = getattr(request.state, "user", None)
    s = db.q1("SELECT * FROM searches WHERE id = ?", (sid,)) if user else None
    if s and (s["user_id"] == user["id"] or (s["user_id"] is None and user["role"] == "admin")):
        return s
    return None


def user_settings(request: Request) -> dict:
    return db.get_settings(uid(request))


def back(path: str, key: str | None = None, err: bool = False, anchor: str = "") -> RedirectResponse:
    url = path + (f"?{'err' if err else 'ok'}={key}" if key else "") + (f"#{anchor}" if anchor else "")
    return RedirectResponse(url, 303)


# ---------------------------------------------------------------- Middleware

SLOW_SECONDS = 0.5   # langsamere Anfragen stehen im Protokoll des Containers


@app.middleware("http")
async def guard(request: Request, call_next):
    started = time.perf_counter()
    request.state.session = None
    path = request_path(request)
    request.state.user = None
    legacy = None
    if not path.startswith(PUBLIC_PREFIXES):
        token, is_legacy = auth.session_token(request.cookies)
        sess = auth.load_session(token)
        user = db.q1("SELECT * FROM users WHERE id = ?", (sess["user_id"],)) if sess else None
        if user and not user["active"]:   # gesperrt: abmelden
            db.ex("DELETE FROM sessions WHERE user_id = ?", (user["id"],))
            sess = user = None
        if not sess:
            target = "/login"
            if request.method == "GET" and path != "/":
                target += "?next=" + quote(path)
            return _with_headers(RedirectResponse(target, 303))
        request.state.session = sess
        request.state.user = user
        legacy = token if is_legacy else None
        match = SEARCH_PATH.match(path)
        if match and not own_search(request, int(match.group(1))):   # fremde Gesuche gibt es für dieses Konto nicht
            return _with_headers(not_found(request))
    resp = await call_next(request)
    if legacy:   # Anmeldung aus „Ebay Watcher“: Cookie unter dem neuen Namen weiterführen
        remaining = int(request.state.session["expires_at"] - time.time())
        set_cookie(resp, request, auth.SESSION_COOKIE, legacy,
                   max_age=max(60, remaining) if request.state.session["remember"] else None)
        resp.delete_cookie(auth.LEGACY_SESSION_COOKIE, path="/")
    elapsed = time.perf_counter() - started
    if request.state.session is not None:
        # Wie lange Heuhaufen selbst gebraucht hat. Steht in den Entwicklertools des Browsers (Netzwerk →
        # Timing): Der Rest der Ladezeit ist das Netz. Nur für Angemeldete.
        resp.headers["Server-Timing"] = f"app;dur={elapsed * 1000:.1f}"
    if elapsed > SLOW_SECONDS:
        log.info("Langsam: %s %s brauchte %.2f s", request.method, path, elapsed)
    return _with_headers(resp)


# Reihenfolge von außen nach innen: Proxy-Angaben prüfen, Größe begrenzen, komprimieren, dann guard (Anmeldung).
# gzip packt Seiten, CSS, JS und JSON auf etwa ein Viertel, Bilder nicht (die sind schon gepackt). Gegen das
# Erraten von Geheimnissen über die Größe (BREACH) steht das Formular-Token jedes Mal anders da (auth.mask_csrf).
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=6)
app.add_middleware(netz.BodyLimit)
app.add_middleware(netz.TrustedProxy)


@app.exception_handler(CsrfFailed)
async def csrf_failed(request: Request, _exc: CsrfFailed):
    return render(request, "message.html", status_code=400, heading="Formular abgelaufen",
                  text="Lade die Seite neu und versuche es noch einmal.", link="/", link_text="Zur Übersicht")


@app.get("/healthz", public=True)
async def healthz(_request: Request):
    return PlainTextResponse("ok")


@app.post("/erinnern/{sid:nr}/{item_id}", public=True)
async def remind_item(request: Request, sid: int, item_id: str):
    """Knopf „1 Min vorher erinnern“ in der Benachrichtigung (ntfy schickt dafür einen POST vom Handy)."""
    if not signed.valid(request.query_params.get("s"), "erinnern", sid, item_id):
        return PlainTextResponse("Ungültiger Link.", 403)
    item = db.q1("SELECT * FROM items WHERE search_id = ? AND item_id = ?", (sid, item_id))
    if not item or item["status"] != "active" or not item["end_time"]:
        return PlainTextResponse("Das Angebot gibt es nicht mehr.", 404)
    if item["end_time"] - time.time() <= Watcher.REMIND_BEFORE + 10:
        return PlainTextResponse("Dafür ist es zu spät, die Auktion endet gleich.", 409)
    db.ex("UPDATE items SET remind = 1, reminded = 0 WHERE search_id = ? AND item_id = ?", (sid, item_id))
    watcher.poke()
    return PlainTextResponse("Erinnerung gesetzt: 1 Minute vor Ende kommt ein Hinweis, "
                             "wenn das Angebot dann noch unter deinem Limit liegt.")


@app.api_route("/bild/{sid:nr}/{item_id}", methods=["GET", "HEAD"], public=True)
async def article_image(request: Request, sid: int, item_id: str):
    """Artikelbild aus dem Bild-Cache. Beim ersten Abruf lädt Heuhaufen es einmal bei der Plattform.
    n: Nummer des Bildes (Galerie), g=1: groß."""
    if not images.valid(sid, item_id, request.query_params.get("s")):
        return PlainTextResponse("Ungültige Bildadresse.", 403)
    n = request.query_params.get("n", "0")
    if not n.isdigit():
        return PlainTextResponse("Bild nicht gefunden.", 404)
    address = images.source(sid, item_id, int(n), request.query_params.get("g") == "1", request.query_params.get("k") == "1")
    if not address or not images.allowed(address):
        return PlainTextResponse("Bild nicht gefunden.", 404)
    path = await images.cached(address)
    if not path:
        # Notlösung: der Browser holt das Bild selbst bei der Plattform, wie ohne Cache
        return RedirectResponse(address, 302, headers={"Cache-Control": "no-store"})
    return FileResponse(path, media_type=images.media_type(path),
                        headers={"Cache-Control": f"private, max-age={images.BROWSER_CACHE_SECONDS}"})


@app.get("/galerie/{sid:nr}/{item_id}")
async def gallery(request: Request, sid: int, item_id: str):
    """Bilder eines Angebots für die Galerie (PhotoSwipe, siehe app.js), mit Breite und Höhe, dazu die
    Seitenleiste (panel) als fertiges HTML. Beim ersten Öffnen lädt Heuhaufen alle Bilder groß bei der
    Plattform und legt sie in den Bild-Cache. Beschreibung und Gebote holt es mit einer Einzelabfrage,
    höchstens alle 10 Minuten (details.py)."""
    if not own_search(request, sid):
        return JSONResponse({"items": []}, 404)
    row = db.q1("SELECT * FROM items WHERE search_id = ? AND item_id = ?", (sid, item_id))
    settings = user_settings(request)
    p = plattformen.of_item(row) if row else None
    if row and row["status"] == "active" and p.details and p.configured(settings) and details.due(item_id):
        try:
            await watcher.refresh(row, settings)
        except PlatformError as e:
            log.info("Galerie %s: %s", item_id, e)   # dann eben mit dem letzten bekannten Stand
    found = images.originals(sid, item_id)
    if not found:
        return JSONResponse({"items": []}, 404)
    paths = await asyncio.gather(*(images.cached(images.source(sid, item_id, n, big=True))
                                   for n in range(len(found))))
    items = []
    for n, (original, path) in enumerate(zip(found, paths)):
        size = images.dimensions(path) if path else None
        if size:   # Bilder, die die Plattform gerade nicht liefert, fehlen in der Galerie
            items.append({"src": images.url(sid, item_id, original, n, big=True), "width": size[0], "height": size[1]})
    return JSONResponse({"items": items, "panel": _gallery_panel(sid, item_id, settings)},
                        headers={"Cache-Control": "no-store"})


def _gallery_panel(sid: int, item_id: str, settings: dict) -> str:
    """Seitenleiste der Galerie: Preis, Zustand, Ø, Gebote, Merkmale und Beschreibung (includes/gallery_panel.html)."""
    s = db.q1("SELECT * FROM searches WHERE id = ?", (sid,))
    if not s:
        return ""
    now = time.time()
    overview = util.search_overview(s, db.q("SELECT * FROM items WHERE search_id = ?", (sid,)), now, db.hidden_ids(sid))
    v = None
    for group in ("matches", "over"):   # Ø wie in der Liste: im Vergleich mit den übrigen Angeboten
        if any(o["item_id"] == item_id for o in overview[group]):
            market.attach(s, settings, overview[group])
            v = next(o for o in overview[group] if o["item_id"] == item_id)
    if v is None:
        v = next((h for h in _hidden_views(s, now) if h["item_id"] == item_id), None)
    row = db.q1("SELECT * FROM items WHERE search_id = ? AND item_id = ?", (sid, item_id))
    if v is None and row:   # beendet oder bei der Plattform verschwunden
        v = {**util.item_view(row, s, now), "kind": "Beendet", "end_time": None, "market": None}
    if v is None:
        return ""
    return templates.get_template("includes/gallery_panel.html").render(
        v=v, d=details.load(item_id), now=now, gone=not row or row["status"] != "active",
        prices_with_shipping=util.with_shipping(settings))


# ---------------------------------------------------------------- Anmeldung

def _login_form(request: Request, next_: str = "/", error: str | None = None,
                username: str = "", status: int = 200) -> HTMLResponse:
    token = secrets.token_urlsafe(24)
    resp = render(request, "login.html", status_code=status, csrf=token, next=safe_next(next_),
                  error=error, username=username)
    set_cookie(resp, request, auth.LOGIN_CSRF_COOKIE, token, max_age=3600)
    return resp


def _complete_login(request: Request, user_id: int, remember: bool, next_: str) -> RedirectResponse:
    db.ex("UPDATE users SET last_login = ? WHERE id = ?", (time.time(), user_id))
    token = auth.create_session(user_id, remember, request.headers.get("user-agent", ""))
    resp = RedirectResponse(next_, 303)
    set_cookie(resp, request, auth.SESSION_COOKIE, token, max_age=auth.REMEMBER_SECONDS if remember else None)
    resp.delete_cookie(auth.LOGIN_CSRF_COOKIE, path="/")
    resp.delete_cookie(auth.PENDING_COOKIE, path="/")
    return resp


@app.get("/login", public=True)
async def login_page(request: Request):
    if auth.load_session(auth.session_token(request.cookies)[0]):
        return RedirectResponse("/", 303)
    return _login_form(request, request.query_params.get("next", "/"))


@app.post("/login", public=True)
async def login(request: Request):
    form = await request.form()
    next_ = safe_next(form.get("next"))
    username = str(form.get("username", "")).strip()[:100]
    password = str(form.get("password", ""))
    remember = form.get("remember") == "1"

    if not auth.csrf_ok(form.get("csrf"), request.cookies.get(auth.LOGIN_CSRF_COOKIE)):
        return _login_form(request, next_, "Das Formular war abgelaufen. Bitte melde dich noch einmal an.", username, 400)

    ip = client_ip(request)
    wait = auth.throttle.wait_seconds(ip, username)
    if wait:
        return _login_form(request, next_, f"Zu viele Fehlversuche. Versuche es in {max(1, wait // 60)} Minuten wieder.",
                           username, 429)

    user = auth.find_login(username)   # Benutzername oder E-Mail-Adresse
    if not auth.verify_password(user, password):
        auth.throttle.fail(ip, username)
        return _login_form(request, next_, "Benutzername oder Passwort stimmt nicht.", username, 401)
    auth.throttle.reset(ip)
    if not user["active"]:
        return _login_form(request, next_, "Dieses Konto ist gesperrt. Wende dich an die Person, die Heuhaufen "
                                           "betreibt.", username, 403)

    if user["totp_enabled"]:
        token = auth.create_session(user["id"], remember, request.headers.get("user-agent", ""), pending=True)
        resp = RedirectResponse("/login/2fa?next=" + quote(next_), 303)
        set_cookie(resp, request, auth.PENDING_COOKIE, token, max_age=auth.PENDING_SECONDS)
        return resp
    return _complete_login(request, user["id"], remember, next_)


@app.get("/login/2fa", public=True)
async def login_2fa_page(request: Request):
    pending = auth.load_session(request.cookies.get(auth.PENDING_COOKIE), pending=True)
    if not pending:
        return RedirectResponse("/login", 303)
    return render(request, "login_2fa.html", csrf=pending["csrf"],
                  next=safe_next(request.query_params.get("next", "/")), error=None)


@app.post("/login/2fa", public=True)
async def login_2fa(request: Request):
    token = request.cookies.get(auth.PENDING_COOKIE)
    pending = auth.load_session(token, pending=True)
    if not pending:
        return RedirectResponse("/login", 303)
    form = await request.form()
    next_ = safe_next(form.get("next"))
    if not auth.csrf_ok(form.get("csrf"), pending["csrf"]):
        return RedirectResponse("/login", 303)

    user = db.q1("SELECT * FROM users WHERE id = ?", (pending["user_id"],))
    if not user or not user["active"]:   # inzwischen gelöscht oder gesperrt
        auth.destroy_session(token)
        return RedirectResponse("/login", 303)
    ip = client_ip(request)
    wait = auth.throttle.wait_seconds(ip, user["username"], codes=True)
    if wait:
        auth.destroy_session(token)
        return _login_form(request, next_, f"Zu viele Fehlversuche. Versuche es in {max(1, wait // 60)} Minuten wieder.",
                           status=429)
    if not auth.verify_totp(user, str(form.get("code", ""))):
        auth.throttle.fail(ip, user["username"], code=True)
        return render(request, "login_2fa.html", status_code=401, csrf=pending["csrf"], next=next_,
                      error="Der Code stimmt nicht. Nimm den aktuellen Code aus deiner Authenticator-App.")
    auth.throttle.reset(ip, user["username"])
    auth.destroy_session(token)
    return _complete_login(request, user["id"], bool(pending["remember"]), next_)


@app.post("/logout")
async def logout(request: Request):
    await checked_form(request)
    auth.destroy_session(auth.session_token(request.cookies)[0])
    resp = RedirectResponse("/login?ok=logout", 303)
    resp.delete_cookie(auth.SESSION_COOKIE, path="/")
    resp.delete_cookie(auth.LEGACY_SESSION_COOKIE, path="/")
    return resp


# ---------------------------------------------------------------- Übersicht

def _notices(request: Request) -> list[dict]:
    s = user_settings(request)
    out = []
    if not plattformen.any_configured(s):
        p = plattformen.get(plattformen.DEFAULT)
        out.append({"text": f"Die Zugangsdaten für {p.name} fehlen, deshalb sucht Heuhaufen noch nicht.",
                    "link": f"/settings#{p.key}", "action": "Eintragen"})
    if not notify.configured(s):
        out.append({"text": "Benachrichtigungen sind noch nicht eingerichtet.",
                    "link": "/settings#benachrichtigungen", "action": "Einrichten"})
    elif watcher.ntfy_error(uid(request)):
        out.append({"text": f"Die letzte Benachrichtigung ist nicht angekommen. {watcher.ntfy_error(uid(request))}",
                    "link": "/settings#benachrichtigungen", "action": "Prüfen"})
    if not s["plz"]:
        out.append({"text": "Ohne Postleitzahl findet Heuhaufen keine Abholangebote in deiner Nähe.",
                    "link": "/settings#standort", "action": "PLZ eintragen"})
    return out


def search_state(s: dict, settings: dict) -> str | None:
    """Läuft gerade eine Suche (Issue #25)? running: Heuhaufen sucht gerade danach, pending: die Suche ist
    angestoßen (neues oder geändertes Gesuch, „Jetzt suchen“) und kommt gleich dran, None: nichts davon.
    Ohne Zugang zu einer Plattform des Gesuchs sucht Heuhaufen gar nicht, dann auch None."""
    if watcher.running == s["id"]:
        return "running"
    if s["active"] and s["last_run"] is None and any(p.configured(settings) for p in plattformen.of_search(s)):
        return "pending"
    return None


@app.get("/suchstatus")
async def search_status(request: Request):
    """Stand der Suche je Gesuch für app.js („Sucht gerade …“, Issue #25): ?ids=3,5 → {"3": "running",
    "5": null}. Nur eigene Gesuche; was nicht dazugehört, fehlt in der Antwort."""
    ids = [int(x) for x in request.query_params.get("ids", "").split(",")[:50] if x.strip().isdigit()]
    settings = user_settings(request)
    out = {}
    for sid in ids:
        s = own_search(request, sid)
        if s:
            out[str(sid)] = search_state(s, settings)
    return JSONResponse(out, headers={"Cache-Control": "no-store"})


# Was beim Öffnen von Heuhaufen erscheint (Issue #28, Einstellungen → Anzeige): die Übersicht der Gesuche
# oder ein Reiter von „Alle Angebote“. Vorgabe: alle Angebote.
START_VIEWS = {"alle": "Alle Angebote", "heute": "Angebote heute", "morgen": "Angebote morgen",
               "uebermorgen": "Angebote übermorgen", "sofortkauf": "Sofortkäufe", "gesuche": "Gesuche"}


def start_view(settings: dict) -> str:
    view = settings.get("start_view") or "alle"
    return view if view in START_VIEWS else "alle"


@app.get("/")
async def home(request: Request):
    view = start_view(user_settings(request))
    return await _dashboard_page(request) if view == "gesuche" else await _offers_page(request, view)


@app.get("/gesuche")
async def dashboard(request: Request):
    return await _dashboard_page(request)


async def _dashboard_page(request: Request) -> HTMLResponse:
    now = time.time()
    settings = user_settings(request)
    searches = db.q("SELECT * FROM searches WHERE user_id = ? ORDER BY active DESC, created_at DESC", (uid(request),))
    hidden = db.hidden_ids_by_search()
    overviews = []
    for s in searches:
        o = util.search_overview(s, db.q("SELECT * FROM items WHERE search_id = ?", (s["id"],)), now, hidden.get(s["id"]))
        o["state"] = search_state(s, settings)
        overviews.append(o)
    overviews.sort(key=util.dashboard_order)
    return render(request, "dashboard.html", active="searches", searches=overviews,
                  notices=_notices(request), last_tick=watcher.last_tick, now=now)


# ---------------------------------------------------------------- Alle Angebote (Issue #9)
# Alle Angebote unter dem Limit aus allen aktiven Gesuchen des Kontos, nach Ende sortiert (Sofortkauf danach).
# Reiter: Auktionen, die heute (bis Mitternacht), morgen oder übermorgen enden, Sofortkauf, alles.

OFFER_TABS = {"heute": "Heute", "morgen": "Morgen", "uebermorgen": "Übermorgen", "sofortkauf": "Sofortkauf",
              "alle": "Alles"}


def _offer_tab(v: dict, now: float) -> str | None:
    """Reiter eines Angebots (außer „alle“): heute, morgen, uebermorgen, sofortkauf oder None (später)."""
    if not v["auction"] or not v.get("end_time"):
        return "sofortkauf"
    return {0: "heute", 1: "morgen", 2: "uebermorgen"}.get(util.days_ahead(v["end_time"], now))


async def _offers_page(request: Request, tab: str) -> HTMLResponse:
    if tab not in OFFER_TABS:
        return not_found(request)
    now = time.time()
    settings = user_settings(request)
    hidden = db.hidden_ids_by_search()
    offers: list[dict] = []
    searches = db.q("SELECT * FROM searches WHERE user_id = ? AND active = 1", (uid(request),))
    for s in searches:
        o = util.search_overview(s, db.q("SELECT * FROM items WHERE search_id = ?", (s["id"],)), now, hidden.get(s["id"]))
        market.attach(o, settings, o["matches"])
        for v in o["matches"]:
            v["search_title"] = o["title"]
            v["tab"] = _offer_tab(v, now)
            offers.append(v)
    offers.sort(key=lambda v: (v["end_time"] is None or not v["auction"], v["end_time"] or 0, v["total"] or 0))
    counts = {key: sum(1 for v in offers if v["tab"] == key) for key in OFFER_TABS}
    counts["alle"] = len(offers)
    shown = offers if tab == "alle" else [v for v in offers if v["tab"] == tab]
    # Leerer Reiter: auf den nächsten zeigen, in dem etwas ist
    later = next((k for k in ("morgen", "uebermorgen", "sofortkauf", "alle") if counts[k] and k != tab), None)
    return render(request, "offers.html", active="searches", tab=tab, tabs=OFFER_TABS, counts=counts, offers=shown,
                  search_count=len(searches), later=later, now=now,
                  has_distance=any(v.get("distance_km") is not None for v in shown))


@app.get("/angebote")
async def offers_start(request: Request):
    """Ohne Reiter: der aus der Startansicht (Issue #28), sonst „Alles“."""
    view = start_view(user_settings(request))
    return await _offers_page(request, view if view in OFFER_TABS else "alle")


@app.get("/angebote/{tab}")
async def offers_tab(request: Request, tab: str):
    return await _offers_page(request, tab)


# ---------------------------------------------------------------- Gesuche

def _form_defaults(settings: dict) -> dict:
    return {
        "name": "", "query": "", "exclude": "", "format": "auction", "location": "DE",
        "max_price_raw": "", "incl_shipping": 1, "free_shipping_only": 0, "condition": "any",
        "defects": util.DEFECTS_DEFAULT,
        "lead_raw": str(db.setting_int(settings, "lead_minutes", 10)), "interval_raw": "",
        "pickup_mode": "radius", "active": 1, "categories": "", "aspects": "", "aspect_rows": [],
        "max_results": result_limit({}, settings),
    }


def _values_from_search(s: dict, settings: dict | None = None) -> dict:
    price = s["max_price"]
    raw = f"{price:.0f}" if float(price).is_integer() else f"{price:.2f}".replace(".", ",")
    return {**s, "max_price_raw": raw, "lead_raw": str(s["lead_minutes"]), "max_results": result_limit(s, settings or {}),
            "interval_raw": str(s["interval_minutes"] or ""), "aspect_rows": kategorien.aspect_rows(s.get("aspects") or "")}


def _parse_search_form(form) -> tuple[dict, dict]:
    def pick(name: str, allowed, default: str) -> str:
        value = form.get(name)
        return value if value in allowed else default

    v = {
        "name": str(form.get("name", "")).strip()[:80],
        "query": str(form.get("query", "")).strip()[:200],
        "exclude": str(form.get("exclude", "")).strip()[:300],
        "format": pick("format", util.FORMAT_LABEL, "auction"),
        "location": pick("location", util.LOCATION_LABEL, "DE"),
        "condition": pick("condition", util.CONDITION_LABEL, "any"),
        "defects": pick("defects", util.DEFECTS_LABEL, util.DEFECTS_DEFAULT),
        "pickup_mode": pick("pickup_mode", ("radius", "all", "hide"), "radius"),
        "incl_shipping": 1 if form.get("incl_shipping") else 0,
        "free_shipping_only": 1 if form.get("free_shipping_only") else 0,
        "active": 1 if form.get("active") else 0,
        "max_price_raw": str(form.get("max_price", "")).strip()[:20],
        "lead_raw": str(form.get("lead_minutes", "")).strip()[:5],
        "interval_raw": str(form.get("interval_minutes", "")).strip()[:5],
        "categories": kategorien.normalize(form.getlist("category")[:50]),
        "max_results": int(pick("max_results", [str(n) for n in RESULT_STEPS], str(RESULT_STEPS[1]))),
    }
    v["aspects"], v["aspect_rows"], aspect_error = kategorien.parse_aspects(form.getlist("aspect_name")[:30],
                                                                            form.getlist("aspect_value")[:30])
    if v["defects"] == "only":   # nur defekte: Neu oder Gebraucht spielt keine Rolle
        v["condition"] = "any"
    errors = {}
    # Ohne Suchbegriff geht es mit Kategorie (Issue #15), aber nicht in einer Hauptkategorie: Da verlangt eBay
    # einen Suchbegriff (Fehler 12013).
    top = [c for c in kategorien.lookup(v["categories"]) if c["known"] and c.get("level") == 1]
    if v["query"] and len(v["query"]) < 2:
        errors["query"] = "Gib mindestens zwei Zeichen ein."
    elif not v["query"] and not v["categories"]:
        errors["query"] = "Gib einen Suchbegriff ein oder wähle unten eine Kategorie."
    elif not v["query"] and top:
        errors["query"] = (f"„{top[0]['name']}“ ist eine Hauptkategorie, dort verlangt eBay einen Suchbegriff. "
                           "Gib einen ein oder wähle eine Unterkategorie.")
    if aspect_error:
        errors["aspects"] = aspect_error
    elif v["aspects"] and not v["categories"]:
        errors["aspects"] = "Wähle dazu eine Kategorie: eBay filtert Artikelmerkmale nur innerhalb einer Kategorie."
    v["max_price"] = util.parse_price(v["max_price_raw"])
    if v["max_price"] is None:
        errors["max_price"] = "Gib einen Betrag über 0 € ein, zum Beispiel 250 oder 249,90."
    try:
        v["lead_minutes"] = int(v["lead_raw"])
        if not 1 <= v["lead_minutes"] <= 180:
            raise ValueError
    except ValueError:
        errors["lead_minutes"] = "Wähle 1 bis 180 Minuten."
        v["lead_minutes"] = 10
    v["interval_minutes"] = None   # leer: Suchintervall aus den Einstellungen
    if v["interval_raw"]:
        if v["interval_raw"].isdigit() and 5 <= int(v["interval_raw"]) <= 240:
            v["interval_minutes"] = int(v["interval_raw"])
        else:
            errors["interval_minutes"] = "Wähle 5 bis 240 Minuten oder lass das Feld leer."
    return v, errors


SEARCH_COLUMNS = ["name", "query", "exclude", "format", "location", "max_price", "incl_shipping",
                  "free_shipping_only", "condition", "defects", "lead_minutes", "interval_minutes", "pickup_mode", "active",
                  "categories", "aspects", "max_results"]


def _render_form(request: Request, values: dict, errors: dict, mode: str, sid: int | None = None,
                 status: int = 200) -> HTMLResponse:
    settings = user_settings(request)
    # Kategorien: vorerst nur eBay (die einzige Plattform mit Kategorien), Auswahl über /kategorien/…
    category_platform = next((p for p in plattformen.ALL.values() if p.categories), None)
    return render(request, "search_form.html", status_code=status, active="searches", values=values,
                  errors=errors, mode=mode, sid=sid, has_plz=bool(settings["plz"]),
                  radius=db.setting_int(settings, "radius_km", 50),
                  interval_default=db.setting_int(settings, "interval_minutes", 15),
                  chosen=kategorien.lookup(values.get("categories", "")), category_platform=category_platform,
                  categories_max=kategorien.MAX_PER_SEARCH, aspects_max=kategorien.MAX_ASPECTS, result_steps=RESULT_STEPS)


@app.get("/searches/new")
async def new_search_page(request: Request):
    return _render_form(request, _form_defaults(user_settings(request)), {}, "new")


@app.post("/searches/new")
async def create_search(request: Request):
    form = await checked_form(request)
    values, errors = _parse_search_form(form)
    if errors:
        return _render_form(request, values, errors, "new", status=422)
    sid = db.ex(
        f"INSERT INTO searches({', '.join(SEARCH_COLUMNS)}, user_id, created_at) "
        f"VALUES ({', '.join('?' * len(SEARCH_COLUMNS))}, ?, ?)",
        [*[values[c] for c in SEARCH_COLUMNS], uid(request), time.time()],
    )
    watcher.poke()
    return back(f"/searches/{sid}", "created")


@app.get("/searches/{sid:nr}")
async def search_detail(request: Request, sid: int):
    s = own_search(request, sid)
    if not s:
        return not_found(request)
    now = time.time()
    overview = util.search_overview(s, db.q("SELECT * FROM items WHERE search_id = ?", (sid,)), now,
                                    db.hidden_ids(sid))
    settings = user_settings(request)
    market.attach(overview, settings, overview["matches"])
    if request.query_params.get("show") == "over":
        market.attach(overview, settings, overview["over"])
    # Ohne JavaScript lassen sich die eingeklappten Listen über ?show=over bzw. ?show=hidden aufklappen
    show = request.query_params.get("show")
    hidden = _hidden_views(s, now) if show == "hidden" else []
    return render(request, "search_detail.html", active="searches", s=overview, now=now,
                  results_max=result_limit(overview, settings), state=search_state(s, settings),
                  show=show, hidden=hidden, categories=kategorien.lookup(s.get("categories")),
                  aspect_text=kategorien.aspect_text(s.get("aspects") or ""))


def _hidden_views(s: dict, now: float) -> list[dict]:
    rows = db.q("SELECT * FROM hidden_items WHERE search_id = ? ORDER BY hidden_at DESC", (s["id"],))
    items = {r["item_id"]: r for r in db.q(
        "SELECT * FROM items WHERE search_id = ? AND item_id IN "
        "(SELECT item_id FROM hidden_items WHERE search_id = ?)", (s["id"], s["id"]))}
    return [util.hidden_view(r, items.get(r["item_id"]), s, now) for r in rows]


@app.get("/searches/{sid:nr}/list/{kind}")
async def search_list(request: Request, sid: int, kind: str):
    """Eingeklappte Listen („zu teuer“, „ausgeblendet“) werden erst beim Aufklappen geladen."""
    s = own_search(request, sid)
    if not s or kind not in ("over", "hidden"):
        return not_found(request)
    now = time.time()
    if kind == "over":
        offers = util.search_overview(s, db.q("SELECT * FROM items WHERE search_id = ?", (sid,)), now,
                                      db.hidden_ids(sid))["over"]
        market.attach(s, user_settings(request), offers)
    else:
        offers = _hidden_views(s, now)
    return render(request, "includes/offer_list.html", offers=offers, kind=kind, sid=sid, now=now)


@app.post("/searches/{sid:nr}/hide")
async def hide_item(request: Request, sid: int):
    form = await checked_form(request)
    item_id = str(form.get("item_id", ""))[:100]
    item = db.q1("SELECT * FROM items WHERE search_id = ? AND item_id = ?", (sid, item_id))
    if not item or not own_search(request, sid):
        return not_found(request)
    db.ex(
        "INSERT INTO hidden_items(search_id, item_id, platform, title, url, image, hidden_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(search_id, item_id) DO NOTHING",
        (sid, item_id, item["platform"], item["title"], item["url"], item["image"], time.time()),
    )
    wieder.remember(sid, item)   # Neueinstellungen dieses Angebots 60 Tage lang ebenfalls ausblenden (Issue #23)
    return back(f"/searches/{sid}", "hidden", anchor="treffer")


@app.post("/searches/{sid:nr}/unhide")
async def unhide_item(request: Request, sid: int):
    form = await checked_form(request)
    item_id = str(form.get("item_id", ""))[:100]
    if not own_search(request, sid):
        return not_found(request)
    copy = db.q1("SELECT * FROM hidden_items WHERE search_id = ? AND item_id = ?", (sid, item_id))
    item = db.q1("SELECT * FROM items WHERE search_id = ? AND item_id = ?", (sid, item_id))
    if copy or item:   # zurückgeholt: auch nicht mehr als Neueinstellung ausblenden (Issue #23)
        wieder.forget(sid, item or {**copy, "location_text": None})
    db.ex("DELETE FROM hidden_items WHERE search_id = ? AND item_id = ?", (sid, item_id))
    return back(f"/searches/{sid}", "unhidden", anchor="treffer")


@app.post("/searches/{sid:nr}/herz")
async def keep_item(request: Request, sid: int):
    """Herz an einer Auktion (Issue #20, Knopf in der Galerie): Heuhaufen verfolgt sie auch über dem Limit und
    meldet sich vor dem Ende wie bei jeder Auktion unter dem Limit (mit dem Knopf „1 Min vorher erinnern“).
    keep=1 setzt das Herz, keep=0 nimmt es weg. Die Erinnerung 1 Minute vorher bleibt davon unberührt."""
    form = await checked_form(request)
    item_id = str(form.get("item_id", ""))[:100]
    s = own_search(request, sid)
    item = db.q1("SELECT * FROM items WHERE search_id = ? AND item_id = ?", (sid, item_id)) if s else None
    if not item or not util.is_auction_for(item, s):
        return not_found(request)
    on = form.get("keep") == "1"
    db.ex("UPDATE items SET keep = ? WHERE search_id = ? AND item_id = ?", (int(on), sid, item_id))
    watcher.poke()
    if "application/json" in request.headers.get("accept", ""):   # aus der Galerie (app.js)
        return JSONResponse({"keep": on}, headers={"Cache-Control": "no-store"})
    return back(f"/searches/{sid}", "kept" if on else "unkept", anchor="treffer")


@app.get("/searches/{sid:nr}/edit")
async def edit_search_page(request: Request, sid: int):
    s = own_search(request, sid)
    if not s:
        return not_found(request)
    return _render_form(request, _values_from_search(s, user_settings(request)), {}, "edit", sid)


@app.post("/searches/{sid:nr}/edit")
async def update_search(request: Request, sid: int):
    form = await checked_form(request)
    if not own_search(request, sid):
        return not_found(request)
    values, errors = _parse_search_form(form)
    if errors:
        return _render_form(request, values, errors, "edit", sid, status=422)
    db.ex(
        f"UPDATE searches SET {', '.join(f'{c} = ?' for c in SEARCH_COLUMNS)}, last_run = NULL, "
        "last_error = NULL WHERE id = ?",
        [*[values[c] for c in SEARCH_COLUMNS], sid],
    )
    market.forget_search(sid)   # Suchbegriff oder Filter können sich geändert haben
    watcher.poke()
    return back(f"/searches/{sid}", "updated")


@app.post("/searches/{sid:nr}/toggle")
async def toggle_search(request: Request, sid: int):
    await checked_form(request)
    s = own_search(request, sid)
    if not s:
        return not_found(request)
    db.ex("UPDATE searches SET active = ?, last_run = NULL WHERE id = ?", (0 if s["active"] else 1, sid))
    watcher.poke()
    return back(f"/searches/{sid}", "paused" if s["active"] else "resumed")


@app.post("/searches/{sid:nr}/run")
async def run_search(request: Request, sid: int):
    await checked_form(request)
    if not own_search(request, sid):
        return not_found(request)
    db.ex("UPDATE searches SET last_run = NULL WHERE id = ?", (sid,))
    watcher.poke()
    return back(f"/searches/{sid}", "run")


@app.post("/searches/{sid:nr}/delete")
async def delete_search(request: Request, sid: int):
    await checked_form(request)
    if not own_search(request, sid):
        return not_found(request)
    db.ex("DELETE FROM searches WHERE id = ?", (sid,))
    return back("/gesuche", "deleted")


# ---------------------------------------------------------------- Kategorien (Auswahl im Gesuch-Formular)
# Liefern HTML-Stücke für den Dialog (includes/category_list.html, app.js „Kategorien“). Gelesen wird nur aus
# der Datenbank (kategorien.py); fehlt der Baum noch, lädt ihn die erste Anfrage mit den eigenen Zugangsdaten.

async def _category_source(request: Request, key: str) -> tuple[object, str | None]:
    """(Plattform, Hinweis falls die Kategorien nicht da sind)."""
    p = plattformen.ALL.get(key)
    if not p or not p.categories:
        return None, "Diese Plattform hat keine Kategorien."
    if kategorien.loaded(p.key):
        return p, None
    settings = user_settings(request)
    if not p.configured(settings):
        return p, f"Die Kategorien kommen von {p.name}. Trage dafür zuerst deine {p.name}-Zugangsdaten ein."
    try:
        await kategorien.refresh(p, settings)   # wartet, falls der Watcher gerade lädt
    except PlatformError as e:
        return p, f"Die Kategorien ließen sich gerade nicht laden: {e}"
    return p, None if kategorien.loaded(p.key) else f"{p.name} hat keine Kategorien geliefert."


def _category_list(request: Request, p, rows: list[dict], **ctx) -> HTMLResponse:
    return render(request, "includes/category_list.html", platform=p, rows=rows, **ctx)


@app.get("/kategorien/{key}")
async def category_children(request: Request, key: str):
    """Unterkategorien von parent (leer: oberste Ebene)."""
    p, problem = await _category_source(request, key)
    if problem:
        return _category_list(request, p, [], problem=problem)
    parent = kategorien.get(p.key, request.query_params.get("parent", "")) if request.query_params.get("parent") else None
    return _category_list(request, p, kategorien.children(p.key, parent["id"] if parent else None), parent=parent,
                          mode="tree")


@app.get("/kategorien/{key}/suche")
async def category_search(request: Request, key: str):
    p, problem = await _category_source(request, key)
    if problem:
        return _category_list(request, p, [], problem=problem)
    text = request.query_params.get("q", "")[:80]
    return _category_list(request, p, kategorien.find(p.key, text), mode="search", text=text)


@app.get("/kategorien/{key}/vorschlaege")
async def category_suggestions(request: Request, key: str):
    """Kategorien passend zum Suchbegriff des Gesuchs (Abfrage bei der Plattform, einen Tag gemerkt)."""
    p, problem = await _category_source(request, key)
    if problem:
        return _category_list(request, p, [], mode="suggest")
    text = request.query_params.get("q", "")[:100]
    rows = await kategorien.suggestions(p, user_settings(request), text)
    return _category_list(request, p, rows, mode="suggest", text=text)


@app.get("/merkmale/{key}")
async def aspect_suggestions(request: Request, key: str):
    """Vorschläge für Artikelmerkmale (Issue #12): Merkmale und Werte in den gewählten Kategorien (?c=…),
    passend zum Suchbegriff (?q=…), mit Anzahl der Angebote (Issue #16, Sortierung in app.js). Abfrage bei
    der Plattform, einen Tag gemerkt (kategorien.py)."""
    p = plattformen.ALL.get(key)
    if not p or not p.categories:
        return JSONResponse({"names": [], "values": {}}, 404)
    data = await kategorien.aspect_suggestions(p, user_settings(request), request.query_params.get("q", ""),
                                               request.query_params.getlist("c")[:10])
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- Einstellungen

def _settings_page(request: Request, errors: dict | None = None, values: dict | None = None,
                   status: int = 200) -> HTMLResponse:
    user = current_user(request)
    current = request.state.session["token_hash"]
    sessions = [
        {**x, "device": util.device_label(x["user_agent"]), "current": x["token_hash"] == current}
        for x in db.q("SELECT * FROM sessions WHERE user_id = ? AND pending_2fa = 0 ORDER BY last_seen DESC",
                      (user["id"],))
    ]
    stored = db.get_settings(user["id"])
    s = {**stored, **(values or {})}
    return render(request, "settings.html", status_code=status, active="settings", s=s, user=user,
                  errors=errors or {}, sessions=sessions, platforms=_platform_panels(stored),
                  start_views=START_VIEWS, start=start_view(s),
                  ntfy_error=watcher.ntfy_error(user["id"]), has_token=bool(s.get("ntfy_token")),
                  image_cache=images.stats() if user["role"] == "admin" else None,   # Cache: für alle gemeinsam
                  category_trees=[(p, kategorien.status(p.key)) for p in plattformen.ALL.values() if p.categories]
                  if user["role"] == "admin" else [],
                  market_lookups_today=market.lookups_today(user["id"]), result_steps=RESULT_STEPS)


def _platform_panels(settings: dict) -> list[dict]:
    """Je Plattform: Zugangsdaten, Abfragen heute nach Zweck (feste Reihenfolge), gestern, letzte Prüfung –
    alles für das Konto, dem diese Einstellungen gehören."""
    labels = {**PURPOSES, "ohne": "Vor dem Update, ohne Zuordnung"}
    user_id = settings.get("_user_id")
    out = []
    for p in plattformen.ALL.values():
        calls = db.api_calls_by_purpose(platform=p.key, user_id=user_id)
        out.append({
            "key": p.key, "name": p.name, "credentials": p.credentials, "configured": p.configured(settings),
            "check": watcher.last_checks.get((user_id, p.key)), "calls": db.api_calls_today(p.key, user_id),
            "purposes": [(label, calls[key]) for key, label in labels.items() if calls.get(key)],
            "calls_yesterday": sum(db.api_calls_by_purpose(1, p.key, user_id).values()),
            "hints": {c.key: plattformen.secret_hint(settings, c.key) for c in p.credentials if c.secret},
        })
    return out


@app.get("/settings")
async def settings_page(request: Request):
    return _settings_page(request)


@app.post("/settings/general")
async def save_general(request: Request):
    form = await checked_form(request)
    admin = request.state.user["role"] == "admin"
    keys = ("radius_km", "lead_minutes", "interval_minutes", "max_results") + (("app_url",) if admin else ())   # Adresse: nur Admin
    values = {k: str(form.get(k, "")).strip() for k in keys}
    values["plz"] = str(form.get("mittelpunkt", "")).strip()   # Feldname ohne „plz“, siehe settings.html
    errors = {}
    if values["plz"] and not re.fullmatch(r"\d{5}", values["plz"]):
        errors["plz"] = "Bitte fünf Ziffern eingeben, zum Beispiel 10115."
    for key, lo, hi in (("radius_km", 1, 500), ("lead_minutes", 1, 180), ("interval_minutes", 5, 240)):
        if not values[key].isdigit() or not lo <= int(values[key]) <= hi:
            errors[key] = f"Wähle eine Zahl von {lo} bis {hi}."
    if values["max_results"] not in [str(n) for n in RESULT_STEPS]:
        values["max_results"] = str(result_limit({}, user_settings(request)))
    if values.get("app_url") and not values["app_url"].startswith(("http://", "https://")):
        errors["app_url"] = "Die Adresse beginnt mit http:// oder https://."
    if errors:
        return _settings_page(request, errors, values, 422)
    old = user_settings(request)
    if (old["plz"], old["radius_km"]) != (values["plz"], values["radius_km"]):
        watcher.forget_pickup(uid(request))   # Abholangebote gleich neu suchen, nicht erst nach einer Stunde
    db.set_settings(values, uid(request))
    watcher.poke()
    return back("/settings", "saved", anchor="standort")


@app.post("/settings/display")
async def save_display(request: Request):
    form = await checked_form(request)
    view = form.get("start_view")
    db.set_settings({"price_with_shipping": "1" if form.get("price_with_shipping") else "0",
                     "start_view": view if view in START_VIEWS else "alle"}, uid(request))
    return back("/settings", "display", anchor="anzeige")


@app.post("/settings/market")
async def save_market(request: Request):
    form = await checked_form(request)
    values = {k: str(form.get(k, "")).strip() for k in ("market_threshold", "market_lookups", "market_months")}
    errors = {}
    for key, lo, hi in (("market_threshold", 1, 90), ("market_lookups", 0, 500),
                        ("market_months", 1, market.MAX_MONTHS)):
        if not values[key].isdigit() or not lo <= int(values[key]) <= hi:
            errors[key] = f"Wähle eine Zahl von {lo} bis {hi}."
    values["market_enabled"] = "1" if form.get("market_enabled") else "0"
    values["market_split"] = "1" if form.get("market_split") else "0"
    if errors:
        return _settings_page(request, errors, values, 422)
    db.set_settings(values, uid(request))
    watcher.poke()
    return back("/settings", "market", anchor="durchschnitt")


@app.post("/settings/ntfy")
async def save_ntfy(request: Request):
    form = await checked_form(request)
    values = {k: str(form.get(k, "")).strip() for k in ("ntfy_url", "ntfy_topic")}
    errors = {}
    if len(values["ntfy_url"]) > 300 or (values["ntfy_url"] and not values["ntfy_url"].startswith(("http://", "https://"))):
        errors["ntfy_url"] = "Die Adresse beginnt mit https://, zum Beispiel https://ntfy.deine-domain.de."
    elif values["ntfy_url"]:   # wohin dieses Konto senden darf: netz.ntfy_problem
        problem = await notify.target_problem(values["ntfy_url"], uid(request))
        if problem:
            errors["ntfy_url"] = problem
    if values["ntfy_topic"] and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", values["ntfy_topic"]):
        errors["ntfy_topic"] = "Erlaubt sind Buchstaben, Ziffern, Binde- und Unterstrich."
    token = str(form.get("ntfy_token", "")).strip()
    if token and not re.fullmatch(r"[\x21-\x7e]{1,300}", token):
        errors["ntfy_token"] = "Ein Access-Token hat keine Leerzeichen, Umlaute oder Sonderzeichen außerhalb von ASCII."
    if errors:
        return _settings_page(request, errors, values, 422)
    if form.get("clear_token"):
        values["ntfy_token"] = ""
    elif token:
        values["ntfy_token"] = token
    db.set_settings(values, uid(request))
    watcher.ntfy_errors.pop(uid(request), None)
    return back("/settings", "saved", anchor="benachrichtigungen")


@app.post("/settings/ntfy/test")
async def test_ntfy(request: Request):
    await checked_form(request)
    try:
        await notify.send(user_settings(request), title="Heuhaufen ist verbunden",
                          message="So sehen deine Benachrichtigungen aus. Alles bereit.",
                          tags=["white_check_mark"], priority=3)
        watcher.ntfy_errors.pop(uid(request), None)
        return back("/settings", "ntfy_sent", anchor="benachrichtigungen")
    except notify.NtfyError as e:
        watcher.ntfy_errors[uid(request)] = str(e)
        return back("/settings", "ntfy_failed", err=True, anchor="benachrichtigungen")


@app.post("/settings/password")
async def change_password(request: Request):
    form = await checked_form(request)
    user = current_user(request)
    current, new, repeat = (str(form.get(k, "")) for k in ("current", "new", "repeat"))
    errors = {}
    if not auth.verify_password(user, current):
        errors["current"] = "Das aktuelle Passwort stimmt nicht."
    elif len(new) < auth.MIN_PASSWORD:
        errors["new"] = f"Das neue Passwort braucht mindestens {auth.MIN_PASSWORD} Zeichen."
    elif new != repeat:
        errors["repeat"] = "Die beiden Eingaben stimmen nicht überein."
    if errors:
        return _settings_page(request, errors, status=422)
    db.ex("UPDATE users SET password_hash = ? WHERE id = ?", (auth.hash_password(new), user["id"]))
    auth.destroy_other_sessions(user["id"], request.state.session["token_hash"])
    return back("/settings", "password", anchor="sicherheit")


@app.post("/settings/2fa/start")
async def start_2fa(request: Request):
    await checked_form(request)
    user = current_user(request)
    if user["totp_enabled"]:
        return back("/settings", anchor="sicherheit")
    secret = auth.new_totp_secret()
    db.ex("UPDATE users SET totp_secret = ? WHERE id = ?", (secret, user["id"]))
    return render(request, "twofactor.html", active="settings", secret=secret,
                  qr=auth.totp_qr_data_uri(secret, user["username"]), error=None)


@app.post("/settings/2fa/enable")
async def enable_2fa(request: Request):
    form = await checked_form(request)
    user = current_user(request)
    if not user["totp_secret"]:
        return back("/settings", anchor="sicherheit")
    if not auth.verify_totp(user, str(form.get("code", ""))):
        return render(request, "twofactor.html", status_code=422, active="settings", secret=user["totp_secret"],
                      qr=auth.totp_qr_data_uri(user["totp_secret"], user["username"]),
                      error="Der Code stimmt nicht. Nimm den aktuellen Code aus deiner Authenticator-App.")
    db.ex("UPDATE users SET totp_enabled = 1 WHERE id = ?", (user["id"],))
    return back("/settings", "2fa_on", anchor="sicherheit")


@app.post("/settings/2fa/disable")
async def disable_2fa(request: Request):
    form = await checked_form(request)
    user = current_user(request)
    if not auth.verify_password(user, str(form.get("password", ""))):
        return _settings_page(request, {"disable_2fa": "Das Passwort stimmt nicht."}, status=422)
    db.ex("UPDATE users SET totp_enabled = 0, totp_secret = NULL WHERE id = ?", (user["id"],))
    return back("/settings", "2fa_off", anchor="sicherheit")


@app.post("/settings/sessions")
async def revoke_sessions(request: Request):
    await checked_form(request)
    auth.destroy_other_sessions(request.state.session["user_id"], request.state.session["token_hash"])
    return back("/settings", "sessions", anchor="sicherheit")


@app.post("/settings/email")
async def save_email(request: Request):
    form = await checked_form(request)
    email = str(form.get("email", "")).strip()[:200]
    error = auth.check_email(email, exclude_id=uid(request)) if email else None
    if error:
        return _settings_page(request, {"email": error}, {"email": email}, 422)
    db.ex("UPDATE users SET email = ? WHERE id = ?", (email or None, uid(request)))
    return back("/settings", "email", anchor="sicherheit")


@app.post("/settings/plattform/{key}")
async def save_platform(request: Request, key: str):
    """Zugangsdaten einer Plattform speichern und gleich prüfen."""
    form = await checked_form(request)
    p = plattformen.ALL.get(key)
    if not p:
        return not_found(request)
    plattformen.save_credentials(p, form, uid(request))
    watcher.last_checks.pop((uid(request), p.key), None)
    if p.configured(user_settings(request)):
        await watcher.check_platform(p.key, uid(request))
        watcher.poke()
    return back("/settings", "credentials", anchor=p.key)


@app.post("/settings/plattform/{key}/test")
async def test_platform(request: Request, key: str):
    await checked_form(request)
    if key not in plattformen.ALL:
        return not_found(request)
    await watcher.check_platform(key, uid(request))
    return back("/settings", "checked", anchor=key)


# ---------------------------------------------------------------- Konten (nur für den Admin)
#
# Jedes Konto ist völlig getrennt: eigene Gesuche, Einstellungen und Zugangsdaten. Der Admin sieht hier
# nur die Konten selbst. Heuhaufen verschickt keine E-Mails: Einladung und Zurücksetzen erzeugen einen
# Link mit fertigem Text, den der Admin aus seinem Mailprogramm schickt (mailto oder kopieren).

def _is_admin(request: Request) -> bool:
    return bool(request.state.user and request.state.user["role"] == "admin")


def _base_url(request: Request) -> str:
    """Adresse für Links: die eingetragene Adresse von Heuhaufen, sonst die, über die der Admin gerade da ist."""
    return (db.get_settings().get("app_url") or "").strip().rstrip("/") or str(request.base_url).rstrip("/")


def _mail(request: Request, kind: str, token: str, expires: float, email: str | None,
          username: str | None = None) -> dict:
    """Link und fertiger Text für die E-Mail an die eingeladene bzw. zurückzusetzende Person."""
    admin = request.state.user["username"]
    until = util.date_time(expires)
    if kind == "invite":
        link = f"{_base_url(request)}/einladung/{token}"
        subject = "Einladung zu Heuhaufen"
        body = (f"Hallo,\n\nich habe dich zu Heuhaufen eingeladen. Heuhaufen beobachtet eBay-Suchen für dich und "
                f"meldet sich per Push-Nachricht aufs Handy, wenn etwas unter deinem Höchstpreis auftaucht.\n\n"
                f"Mit diesem Link legst du dein Konto an (gültig bis {until}, nur einmal):\n{link}\n\n"
                f"Dafür brauchst du:\n"
                f"- ein eigenes Konto im eBay Developer Program mit einem Production-Keyset (App ID und Cert ID), "
                f"Anleitung: {config.REPO_URL}#voraussetzungen\n"
                f"- die App ntfy auf dem Handy für die Benachrichtigungen\n\nViele Grüße\n{admin}")
    else:
        link = f"{_base_url(request)}/zuruecksetzen/{token}"
        subject = "Neues Passwort für Heuhaufen"
        body = (f"Hallo {username},\n\nmit diesem Link legst du ein neues Passwort für Heuhaufen fest "
                f"(gültig bis {until}, nur einmal):\n{link}\n\nDie Zwei-Faktor-Anmeldung ist danach ausgeschaltet. "
                f"Du kannst sie in den Einstellungen wieder einschalten.\n\nViele Grüße\n{admin}")
    mailto = None
    if email:
        mailto = (f"mailto:{quote(email, safe='@')}?subject={quote(subject, safe='')}"
                  f"&body={quote(body.replace(chr(10), chr(13) + chr(10)), safe='')}")
    return {"kind": kind, "email": email, "username": username, "link": link, "until": until,
            "subject": subject, "body": body, "mailto": mailto}


def _users_page(request: Request, created: dict | None = None, errors: dict | None = None,
                values: dict | None = None, status: int = 200) -> HTMLResponse:
    users = db.q("SELECT id, username, email, role, active, last_login, created_at, totp_enabled FROM users "
                 "ORDER BY role = 'admin' DESC, username COLLATE NOCASE")
    invites = db.q("SELECT id, email, created_at, expires_at FROM user_tokens WHERE kind = 'invite' "
                   "AND used_at IS NULL ORDER BY created_at DESC")
    return render(request, "users.html", status_code=status, active="users", users=users, invites=invites,
                  created=created, errors=errors or {}, values=values or {}, now=time.time(), me=uid(request),
                  has_app_url=bool((db.get_settings().get("app_url") or "").strip()))


def _other_user(request: Request, user_id: int) -> dict | None:
    """Ein anderes Konto als das eigene, aber nicht das des Admins."""
    row = db.q1("SELECT * FROM users WHERE id = ?", (user_id,))
    return row if row and row["id"] != uid(request) and row["role"] != "admin" else None


@app.get("/nutzer")
async def users_page(request: Request):
    if not _is_admin(request):
        return not_found(request)
    return _users_page(request)


@app.post("/nutzer/einladen")
async def invite_user(request: Request):
    form = await checked_form(request)
    if not _is_admin(request):
        return not_found(request)
    email = str(form.get("email", "")).strip()[:200]
    error = auth.check_email(email)
    if error:
        return _users_page(request, errors={"email": error}, values={"email": email}, status=422)
    token, expires = auth.create_token("invite", uid(request), email=email)
    return _users_page(request, created=_mail(request, "invite", token, expires, email))


@app.post("/nutzer/einladung/{tid:nr}/neu")
async def renew_invite(request: Request, tid: int):
    await checked_form(request)
    row = db.q1("SELECT * FROM user_tokens WHERE id = ? AND kind = 'invite' AND used_at IS NULL", (tid,))
    if not _is_admin(request) or not row:
        return not_found(request)
    token, expires = auth.create_token("invite", uid(request), email=row["email"])
    return _users_page(request, created=_mail(request, "invite", token, expires, row["email"]))


@app.post("/nutzer/einladung/{tid:nr}/zurueckziehen")
async def revoke_invite(request: Request, tid: int):
    await checked_form(request)
    if not _is_admin(request):
        return not_found(request)
    db.ex("DELETE FROM user_tokens WHERE id = ? AND kind = 'invite' AND used_at IS NULL", (tid,))
    return back("/nutzer", "invite_revoked")


@app.post("/nutzer/{user_id:nr}/zuruecksetzen")
async def reset_link(request: Request, user_id: int):
    await checked_form(request)
    user = _other_user(request, user_id) if _is_admin(request) else None
    if not user:
        return not_found(request)
    token, expires = auth.create_token("reset", uid(request), email=user["email"], user_id=user["id"])
    return _users_page(request, created=_mail(request, "reset", token, expires, user["email"], user["username"]))


@app.post("/nutzer/{user_id:nr}/sperren")
async def lock_user(request: Request, user_id: int):
    await checked_form(request)
    user = _other_user(request, user_id) if _is_admin(request) else None
    if not user:
        return not_found(request)
    db.ex("UPDATE users SET active = ? WHERE id = ?", (0 if user["active"] else 1, user["id"]))
    if user["active"]:
        db.ex("DELETE FROM sessions WHERE user_id = ?", (user["id"],))   # sofort abmelden
    return back("/nutzer", "user_locked" if user["active"] else "user_unlocked", anchor="konten")


@app.post("/nutzer/{user_id:nr}/loeschen")
async def delete_user(request: Request, user_id: int):
    await checked_form(request)
    user = _other_user(request, user_id) if _is_admin(request) else None
    if not user:
        return not_found(request)
    db.ex("DELETE FROM users WHERE id = ?", (user["id"],))   # Gesuche, Einstellungen, Sitzungen folgen
    db.ex("DELETE FROM api_usage WHERE user_id = ?", (user["id"],))
    db.ex("DELETE FROM api_calls WHERE user_id = ?", (user["id"],))
    return back("/nutzer", "user_deleted", anchor="konten")


# ---------------------------------------------------------------- Einladung annehmen, Passwort zurücksetzen
# Ohne Anmeldung erreichbar (PUBLIC_PREFIXES). Formular-Schutz wie bei der Anmeldung (LOGIN_CSRF_COOKIE).

def _account_form(request: Request, mode: str, token: str, row: dict, errors: dict | None = None,
                  values: dict | None = None, status: int = 200) -> HTMLResponse:
    csrf = secrets.token_urlsafe(24)
    user = db.q1("SELECT username FROM users WHERE id = ?", (row["user_id"],)) if mode == "reset" else None
    resp = render(request, "account.html", status_code=status, csrf=csrf, mode=mode, token=token, row=row,
                  username=user["username"] if user else None, errors=errors or {}, values=values or {})
    set_cookie(resp, request, auth.LOGIN_CSRF_COOKIE, csrf, max_age=3600)
    return resp


def _link_invalid(request: Request) -> HTMLResponse:
    return render(request, "message.html", status_code=410, heading="Link nicht mehr gültig",
                  text="Dieser Link ist abgelaufen oder wurde schon benutzt. Bitte um einen neuen.",
                  link="/login", link_text="Zur Anmeldung")


@app.get("/einladung/{token}", public=True)
async def invite_page(request: Request, token: str):
    row = auth.load_token(token, "invite")
    return _account_form(request, "invite", token, row) if row else _link_invalid(request)


@app.post("/einladung/{token}", public=True)
async def accept_invite(request: Request, token: str):
    row = auth.load_token(token, "invite")
    if not row:
        return _link_invalid(request)
    form = await request.form()
    username = str(form.get("username", "")).strip()[:40]
    password, repeat = str(form.get("password", "")), str(form.get("repeat", ""))
    if not auth.csrf_ok(form.get("csrf"), request.cookies.get(auth.LOGIN_CSRF_COOKIE)):
        return _account_form(request, "invite", token, row, {"form": "Das Formular war abgelaufen. Bitte noch einmal."},
                             {"username": username}, 400)
    errors = {k: v for k, v in (("username", auth.check_username(username)),
                                ("email", auth.check_email(row["email"])),
                                ("password", auth.check_password(password, repeat))) if v}
    if errors:
        return _account_form(request, "invite", token, row, errors, {"username": username}, 422)
    user_id = auth.create_user(username, row["email"], password)
    auth.use_token(row, user_id)
    log.info("Konto '%s' über eine Einladung angelegt.", username)
    return _complete_login(request, user_id, False, "/settings?ok=welcome#ebay")


@app.get("/zuruecksetzen/{token}", public=True)
async def reset_page(request: Request, token: str):
    row = auth.load_token(token, "reset")
    return _account_form(request, "reset", token, row) if row else _link_invalid(request)


@app.post("/zuruecksetzen/{token}", public=True)
async def reset_submit(request: Request, token: str):
    row = auth.load_token(token, "reset")
    if not row:
        return _link_invalid(request)
    form = await request.form()
    password, repeat = str(form.get("password", "")), str(form.get("repeat", ""))
    if not auth.csrf_ok(form.get("csrf"), request.cookies.get(auth.LOGIN_CSRF_COOKIE)):
        return _account_form(request, "reset", token, row, {"form": "Das Formular war abgelaufen. Bitte noch einmal."},
                             status=400)
    error = auth.check_password(password, repeat)
    if error:
        return _account_form(request, "reset", token, row, {"password": error}, status=422)
    auth.reset_password(row["user_id"], password)
    auth.use_token(row)
    resp = RedirectResponse("/login?ok=reset", 303)
    resp.delete_cookie(auth.LOGIN_CSRF_COOKIE, path="/")
    return resp
