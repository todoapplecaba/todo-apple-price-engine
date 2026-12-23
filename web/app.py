"""Página privada para Juan y Fiamma.

Pegar las listas de cada proveedor, revisar pendientes, aprobar y descargar.
Nada se envía solo: los archivos se descargan recién después de aprobar.

Variables de entorno:
    USUARIOS   "juan:clave;fiamma:clave"
    USUARIOS_ARCHIVO  archivo con las contraseñas ya cifradas (en la Mac). Si no existe, la página
               pide elegirlas la primera vez que se abre (solo desde la misma Mac).
    SECRET_KEY clave larga y aleatoria para las sesiones (obligatoria en el servidor)
    DATOS      carpeta donde se guardan listas, historial y salidas (por defecto ./datos)
    RESPALDO   carpeta donde se copia DATOS después de cada cambio. Por defecto, en la Mac,
               "iCloud Drive/Todo Apple Listas - respaldo" si iCloud Drive está activado.
"""
from __future__ import annotations

import html
import json
import os
import re
import secrets
import shutil
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path

from flask import Flask, abort, redirect, render_template_string, request, send_file, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from motor.__main__ import procesar
from motor.precios import RAIZ, cargar_reglas

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=os.environ.get("HTTPS", "0") == "1",
                  PERMANENT_SESSION_LIFETIME=timedelta(days=14))
DATOS = Path(os.environ.get("DATOS", RAIZ / "datos"))
_ICLOUD = Path.home() / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
RESPALDO = Path(os.environ["RESPALDO"]) if os.environ.get("RESPALDO") else (
    _ICLOUD / "Todo Apple Listas - respaldo" if _ICLOUD.is_dir() else None)
ARGENTINA = timezone(timedelta(hours=-3))


def respaldar() -> bool:
    """Copia listas pegadas, historial y salidas a la carpeta de respaldo (iCloud Drive).

    No borra nada en el respaldo y nunca corta el trabajo si falla."""
    if not RESPALDO or not DATOS.exists():
        return False
    try:
        shutil.copytree(DATOS, RESPALDO / "datos", dirs_exist_ok=True)
        # Una aprobación que ya no vale en la Mac tampoco puede quedar valiendo en el respaldo
        for viejo in (RESPALDO / "datos" / "salidas").glob("*/aprobado.json"):
            dia = DATOS / "salidas" / viejo.parent.name
            if dia.is_dir() and not (dia / "aprobado.json").exists():   # un día que falta en la Mac no se toca
                viejo.replace(viejo.with_name("aprobado-anterior.json"))
        return True
    except OSError as e:
        app.logger.warning("no se pudo copiar el respaldo: %s", e)
        return False
DESCARGAS_CON_APROBACION = ("Lista mayorista", "Lista minorista")


def _usuarios() -> dict[str, str]:
    salida = {}
    for par in os.environ.get("USUARIOS", "").split(";"):
        if ":" in par:
            u, c = par.split(":", 1)
            salida[u.strip().lower()] = generate_password_hash(c.strip(), method="pbkdf2:sha256")  # el Python de macOS no trae scrypt
    return salida


ARCHIVO_USUARIOS = Path(os.environ["USUARIOS_ARCHIVO"]) if os.environ.get("USUARIOS_ARCHIVO") else None
NOMBRES = ("juan", "fiamma")


def _leer_archivo_usuarios() -> dict[str, str]:
    if ARCHIVO_USUARIOS and ARCHIVO_USUARIOS.exists():
        texto = ARCHIVO_USUARIOS.read_text(encoding="utf-8").strip()
        if not texto.startswith("{"):  # formato viejo "juan:clave;fiamma:clave", elegido en Terminal
            return {u.strip().lower(): generate_password_hash(c.strip(), method="pbkdf2:sha256")
                    for u, c in (par.split(":", 1) for par in texto.split(";") if ":" in par)}
        try:
            datos = json.loads(texto)
            return {u: h for u, h in datos.items() if isinstance(h, str)}
        except ValueError:
            return {}
    return {}


USUARIOS = _usuarios() or _leer_archivo_usuarios()


def _falta_configurar() -> bool:
    return not USUARIOS and ARCHIVO_USUARIOS is not None


@app.before_request
def _primera_vez():
    if _falta_configurar() and request.endpoint not in ("primera_vez", "static"):
        return redirect(url_for("primera_vez"))


def requiere_login(f):
    @wraps(f)
    def envuelta(*a, **k):
        if session.get("usuario") not in USUARIOS:
            return redirect(url_for("login"))
        return f(*a, **k)
    return envuelta


def _csrf() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


def _validar_csrf() -> None:
    esperado = session.get("csrf", "")
    if not esperado or not secrets.compare_digest(request.form.get("csrf", ""), esperado):
        abort(400)


def _fecha_ok(fecha: str) -> str:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha):
        abort(404)
    return fecha


def _carpeta(fecha: str) -> Path:
    return DATOS / "salidas" / _fecha_ok(fecha)


def _aprobacion(fecha: str) -> dict | None:
    p = _carpeta(fecha) / "aprobado.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _md_a_html(md: str) -> str:
    """Convierte el reporte (markdown simple) a HTML."""
    salida, en_lista = [], False
    for linea in md.splitlines():
        t = html.escape(linea)
        t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
        t = re.sub(r"`(.+?)`", r'<code>\1</code>', t)
        if linea.startswith("- ") or linea.startswith("  "):
            if not en_lista:
                salida.append("<ul>")
                en_lista = True
            cls = ' class="sub"' if linea.startswith("  ") else ""
            salida.append(f"<li{cls}>{t.strip()[2:] if t.strip().startswith('- ') else t.strip()}</li>")
            continue
        if en_lista:
            salida.append("</ul>")
            en_lista = False
        if linea.startswith("## "):
            titulo = t[3:]
            cls = "pend" if "Pendientes" in linea else ""
            salida.append(f'<h3 class="{cls}">{titulo}</h3>')
        elif linea.startswith("# "):
            continue
        elif t.strip():
            salida.append(f"<p>{t}</p>")
    if en_lista:
        salida.append("</ul>")
    return "\n".join(salida)


BASE = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Todo Apple · Listas</title>
<style>
body{font-family:-apple-system,BlinkMacSystemFont,Inter,Arial,sans-serif;margin:0;background:#f6f6f7;color:#111}
header{background:#111;color:#fff;padding:12px 16px;display:flex;justify-content:space-between;align-items:center}
header a{color:#fff;text-decoration:none;margin-left:14px;font-size:14px}
main{max-width:900px;margin:0 auto;padding:16px}
.card{background:#fff;border-radius:12px;padding:16px;margin-bottom:14px;box-shadow:0 1px 2px #0001}
label{font-weight:600;display:block;margin:10px 0 4px}
textarea{width:100%;min-height:90px;box-sizing:border-box;border:1px solid #ccc;border-radius:8px;padding:8px;font:13px ui-monospace,Menlo,monospace}
input{border:1px solid #ccc;border-radius:8px;padding:8px;font-size:15px}
button,.boton{background:#e8590c;color:#fff;border:0;border-radius:8px;padding:10px 16px;font-size:15px;font-weight:600;text-decoration:none;display:inline-block;cursor:pointer}
.boton.gris{background:#555}.ok{color:#2b8a3e;font-weight:700}.borrador{color:#c92a2a;font-weight:700}
h3.pend{color:#c92a2a} li.sub{list-style:circle;margin-left:18px;color:#555} code{font-size:11px;color:#666;word-break:break-all}
pre{white-space:pre-wrap;font-size:12px;background:#fafafa;border:1px solid #eee;padding:10px;border-radius:8px;max-height:420px;overflow:auto}
table{border-collapse:collapse;width:100%;font-size:14px} td{padding:6px;border-bottom:1px solid #eee}
.ayuda{color:#666;font-size:13px}.error{color:#c92a2a;font-weight:600}
</style></head><body>
<header><b>Todo Apple · Listas</b><span>{% if session.usuario %}<a href="{{ url_for('inicio') }}">Cargar</a><a href="{{ url_for('historial') }}">Historial</a><a href="{{ url_for('salir') }}">Salir</a>{% endif %}</span></header>
<main>{{ contenido|safe }}</main></body></html>"""


def pagina(plantilla: str, **ctx) -> str:
    contenido = render_template_string(plantilla, csrf=_csrf(), **ctx)
    return render_template_string(BASE, contenido=contenido)


@app.route("/entrar", methods=["GET", "POST"])
def login():
    error = ""
    if request.method == "POST":
        u = request.form.get("usuario", "").strip().lower()
        if u in USUARIOS and check_password_hash(USUARIOS[u], request.form.get("clave", "")):
            session.clear()
            session.permanent = True
            session["usuario"] = u
            return redirect(url_for("inicio"))
        error = "Usuario o contraseña incorrectos."
    return pagina("""<div class="card"><h2>Entrar</h2>
<form method="post"><label>Usuario</label><input name="usuario" autocomplete="username">
<label>Contraseña</label><input name="clave" type="password" autocomplete="current-password"><br><br>
<button>Entrar</button> <span class="error">{{ error }}</span></form></div>""", error=error)


@app.route("/primera-vez", methods=["GET", "POST"])
def primera_vez():
    if not _falta_configurar():
        return redirect(url_for("login"))
    if request.remote_addr not in ("127.0.0.1", "::1"):
        abort(403)  # las contraseñas se eligen solo desde la misma Mac
    error = ""
    if request.method == "POST":
        _validar_csrf()
        claves = {}
        for u in NOMBRES:
            c1, c2 = request.form.get(f"{u}_1", ""), request.form.get(f"{u}_2", "")
            if len(c1) < 4:
                error = f"La contraseña de {u.capitalize()} tiene que tener al menos 4 caracteres."
                break
            if c1 != c2:
                error = f"Las dos contraseñas de {u.capitalize()} no son iguales."
                break
            claves[u] = generate_password_hash(c1, method="pbkdf2:sha256")
        if not error:
            ARCHIVO_USUARIOS.parent.mkdir(parents=True, exist_ok=True)
            ARCHIVO_USUARIOS.write_text(json.dumps(claves), encoding="utf-8")
            os.chmod(ARCHIVO_USUARIOS, 0o600)
            USUARIOS.update(claves)
            return redirect(url_for("login"))
    return pagina("""<div class="card"><h2>Primera vez: elegir contraseñas</h2>
<p class="ayuda">Esto se hace una sola vez. Cada uno elige la suya y la escribe dos veces.</p>
<form method="post"><input type="hidden" name="csrf" value="{{ csrf }}">
{% for u in nombres %}<h3>{{ u|capitalize }}</h3>
<label>Contraseña</label><input name="{{ u }}_1" type="password" autocomplete="new-password">
<label>Repetir contraseña</label><input name="{{ u }}_2" type="password" autocomplete="new-password">
{% endfor %}<br><br><button>Guardar</button> <span class="error">{{ error }}</span></form></div>""",
                  nombres=NOMBRES, error=error)


@app.route("/salir")
def salir():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@requiere_login
def inicio():
    hoy = datetime.now(ARGENTINA).date().isoformat()
    proveedores = cargar_reglas()["proveedores"]
    return pagina("""<div class="card"><h2>Cargar las listas del día</h2>
<p class="ayuda">Pegá cada lista tal cual llega por WhatsApp. Si un proveedor mandó varios mensajes, pegalos todos juntos en su casilla.
Si no mandó lista, dejala vacía y quedan sus últimos precios. Si ya cargaste ese día, pegá solo los mensajes nuevos: se suman a los anteriores. Nada se envía: después revisás y aprobás.</p>
<form method="post" action="{{ url_for('procesar_dia') }}">
<input type="hidden" name="csrf" value="{{ csrf }}">
<label>Fecha</label><input type="date" name="fecha" value="{{ hoy }}">
{% for p in proveedores %}<label>{{ p.id }}. {{ p.nombre }}{% if p.descuento %} <span class="ayuda">(descuento USD {{ p.descuento }})</span>{% endif %}</label>
<textarea name="lista_{{ p.id }}" placeholder="Pegá acá la lista de {{ p.nombre }}"></textarea>{% endfor %}
<br><br><button>Procesar</button></form></div>""", hoy=hoy, proveedores=proveedores)


@app.route("/procesar", methods=["POST"])
@requiere_login
def procesar_dia():
    _validar_csrf()
    fecha = _fecha_ok(request.form.get("fecha", ""))
    listas = []
    for p in cargar_reglas()["proveedores"]:
        texto = request.form.get(f"lista_{p['id']}", "").strip()
        if texto:
            listas.append((p["id"], texto))
    if not listas:
        return pagina('<div class="card"><p class="error">No pegaste ninguna lista.</p>'
                      '<a class="boton gris" href="{{ url_for(\'inicio\') }}">Volver</a></div>')
    carpeta = procesar(datetime.fromisoformat(fecha).date(), listas, DATOS)
    (carpeta / "aprobado.json").unlink(missing_ok=True)  # cualquier cambio vuelve a necesitar aprobación
    (carpeta / "cargado.json").write_text(json.dumps({"por": session["usuario"],
                                                     "cuando": datetime.now(ARGENTINA).isoformat(timespec="minutes")}),
                                          encoding="utf-8")
    respaldar()
    return redirect(url_for("dia", fecha=fecha))


@app.route("/dia/<fecha>")
@requiere_login
def dia(fecha):
    carpeta = _carpeta(fecha)
    if not (carpeta / "reporte.md").exists():
        abort(404)
    reporte = _md_a_html((carpeta / "reporte.md").read_text(encoding="utf-8"))
    may = (carpeta / f"Lista mayorista {fecha}.txt").read_text(encoding="utf-8")
    mino = (carpeta / f"Lista minorista {fecha}.txt").read_text(encoding="utf-8")
    hay_pdf = (carpeta / f"Lista minorista {fecha}.pdf").exists()
    return pagina("""<div class="card"><h2>Listas del {{ fecha[8:] }}/{{ fecha[5:7] }}/{{ fecha[:4] }}</h2>
{% if aprobado %}<p class="ok">Aprobadas por {{ aprobado.por|capitalize }} ({{ aprobado.cuando[:16].replace('T',' ') }})</p>
<a class="boton" href="{{ url_for('archivo', fecha=fecha, nombre='Lista mayorista ' ~ fecha ~ '.txt') }}">TXT mayorista</a>
<a class="boton" href="{{ url_for('archivo', fecha=fecha, nombre='Lista minorista ' ~ fecha ~ '.txt') }}">TXT minorista</a>
{% if hay_pdf %}<a class="boton" href="{{ url_for('archivo', fecha=fecha, nombre='Lista minorista ' ~ fecha ~ '.pdf') }}">PDF minorista</a>{% endif %}
{% else %}<p class="borrador">Borrador: revisá los pendientes y aprobá para poder descargar.</p>
<form method="post" action="{{ url_for('aprobar', fecha=fecha) }}"><input type="hidden" name="csrf" value="{{ csrf }}">
<button>Aprobar listas</button></form>{% endif %}
<p><a href="{{ url_for('archivo', fecha=fecha, nombre='costos.csv') }}">Planilla de costos (uso interno)</a></p></div>
<div class="card">{{ reporte|safe }}</div>
<div class="card"><h3>Vista previa mayorista</h3><pre>{{ may }}</pre></div>
<div class="card"><h3>Vista previa minorista</h3><pre>{{ mino }}</pre></div>""",
                  fecha=fecha, aprobado=_aprobacion(fecha), reporte=reporte, may=may, mino=mino, hay_pdf=hay_pdf)


@app.route("/dia/<fecha>/aprobar", methods=["POST"])
@requiere_login
def aprobar(fecha):
    _validar_csrf()
    carpeta = _carpeta(fecha)
    if not carpeta.exists():
        abort(404)
    (carpeta / "aprobado.json").write_text(json.dumps({"por": session["usuario"],
                                                      "cuando": datetime.now(ARGENTINA).isoformat(timespec="minutes")}),
                                           encoding="utf-8")
    respaldar()
    return redirect(url_for("dia", fecha=fecha))


@app.route("/dia/<fecha>/archivo/<path:nombre>")
@requiere_login
def archivo(fecha, nombre):
    carpeta = _carpeta(fecha)
    ruta = (carpeta / nombre).resolve()
    if ruta.parent != carpeta.resolve() or not ruta.exists() or ruta.suffix not in (".txt", ".pdf", ".csv"):
        abort(404)
    if nombre.startswith(DESCARGAS_CON_APROBACION) and not _aprobacion(fecha):
        abort(403)
    return send_file(ruta, as_attachment=True, download_name=nombre)


@app.route("/historial")
@requiere_login
def historial():
    carpeta = DATOS / "salidas"
    dias = sorted((p.name for p in carpeta.iterdir() if p.is_dir()), reverse=True) if carpeta.exists() else []
    filas = [(d, _aprobacion(d)) for d in dias]
    return pagina("""<div class="card"><h2>Historial</h2>{% if not filas %}<p>Todavía no hay listas cargadas.</p>{% endif %}
<table>{% for d, a in filas %}<tr><td><a href="{{ url_for('dia', fecha=d) }}">{{ d }}</a></td>
<td>{% if a %}<span class="ok">Aprobada</span>{% else %}<span class="borrador">Borrador</span>{% endif %}</td></tr>{% endfor %}</table></div>""",
                  filas=filas)


if __name__ == "__main__":
    respaldar()
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 8000)))
