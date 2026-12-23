"""Archivos de salida: TXT mayorista y minorista para WhatsApp, planilla de costos y reporte.

Formato copiado de las listas de Juan del 18 y 21/12 (documento, sección 8).
"""
from __future__ import annotations

import csv
import re
from datetime import date
from pathlib import Path

from .normalizar import CATEGORIAS, NOTAS_CATEGORIA, ORDEN_IPHONE
from .precios import Aviso, Fila

SEPARADOR = "\n\n- - - - - - - - - -\n\n\n"


def _num_capacidad(variante: str) -> float:
    m = re.search(r"(\d+)\s?(GB|TB)", variante)
    if not m:
        return 0
    return int(m.group(1)) * (1024 if m.group(2) == "TB" else 1)


def _orden_grupo(categoria: str, grupo: str) -> tuple:
    if categoria == "iphone":
        modelo = grupo.replace("iPhone ", "")
        return (ORDEN_IPHONE.index(modelo) if modelo in ORDEN_IPHONE else 99, grupo)
    return (0, grupo)


def _agrupar_colores(filas: list[Fila], campo: str) -> list[tuple[str, str, int, list[str]]]:
    """(grupo, variante, precio, colores): los colores con el mismo precio van juntos."""
    juntos: dict[tuple[str, str, int], list[str]] = {}
    for f in filas:
        precio = getattr(f, campo)
        juntos.setdefault((f.grupo, f.variante, precio), []).append(f.color)
    return [(g, v, p, sorted(c for c in cs if c != "Todos")) for (g, v, p), cs in juntos.items()]


def lista_whatsapp(filas: list[Fila], fecha: date, campo: str) -> str:
    """campo: 'mayorista' o 'minorista'."""
    bloques = []
    dia = fecha.strftime("%d/%m")
    for cat, emoji, titulo, _, agrupada in CATEGORIAS:
        de_cat = [f for f in filas if f.categoria == cat]
        if not de_cat:
            continue
        lineas = [f"{emoji} *{titulo}*", f"{dia} · Precios en USD"]
        if cat in NOTAS_CATEGORIA:
            lineas.append(NOTAS_CATEGORIA[cat])
        renglones = _agrupar_colores(de_cat, campo)
        if agrupada:
            grupos = sorted({g for g, _, _, _ in renglones}, key=lambda g: _orden_grupo(cat, g))
            for g in grupos:
                lineas.append("")
                lineas.append(f"*{g}*")
                del_grupo = sorted((r for r in renglones if r[0] == g),
                                   key=lambda r: (_num_capacidad(r[1]), r[1], r[2]))
                for _, v, p, cs in del_grupo:
                    lineas.append(" · ".join([v, f"U$ {p}"] + ([", ".join(cs)] if cs else [])))
        else:
            lineas.append("")
            for g, v, p, cs in sorted(renglones, key=lambda r: (r[0].lower(), r[2])):
                nombre = f"{g} {v}".strip()
                lineas.append("▪️ " + " · ".join([nombre, f"U$ {p}"] + ([", ".join(cs)] if cs else [])))
        bloques.append("\n".join(lineas))
    return SEPARADOR.join(bloques) + "\n"


def planilla_costos(filas: list[Fila], nombres: dict[int, str], ruta: Path) -> None:
    """Uso interno: costo de cada proveedor, mejor costo, dónde comprar y precios de venta."""
    ids = sorted(nombres)
    with ruta.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Categoría", "Producto", "Color"] + [f"{i}. {nombres[i]}" for i in ids]
                   + ["Mejor costo", "Dónde comprar", "Mayorista", "Minorista", "Costo por cantidad"])
        orden = {c[0]: i for i, c in enumerate(CATEGORIAS)}
        for fl in sorted(filas, key=lambda x: (orden.get(x.categoria, 99), _orden_grupo(x.categoria, x.grupo),
                                                _num_capacidad(x.variante), x.variante, x.color)):
            cant = " ".join(f"x{n}: {v}" for n, v in sorted(fl.por_cantidad.items()))
            w.writerow([fl.categoria, f"{fl.grupo} {fl.variante}".strip(), fl.color]
                       + [fl.costos.get(i, "") for i in ids]
                       + [fl.mejor, " o ".join(nombres[i] for i in fl.donde), fl.mayorista, fl.minorista, cant])


def reporte(fecha: date, cargas_info: list[dict], avisos: list[Aviso], cambios: list[dict],
            nombres: dict[int, str]) -> str:
    l = [f"# Carga del {fecha.strftime('%d/%m/%Y')}", ""]
    l.append("## Listas recibidas")
    for c in cargas_info:
        extra = " (lista parcial: solo se actualizó lo que vino)" if c["parcial"] else ""
        l.append(f"- {c['proveedor']}. {nombres[c['proveedor']]}: {c['renglones']} renglones cargados{extra}")
        if c.get("salieron"):
            l.append(f"  - Ya no figuran (se sacan de este proveedor): {', '.join(c['salieron'][:15])}"
                     + (" y otros" if len(c["salieron"]) > 15 else ""))
    sin = [i for i in sorted(nombres) if i not in {c["proveedor"] for c in cargas_info}]
    if sin:
        l.append(f"- Sin lista hoy (quedan sus últimos precios): {', '.join(nombres[i] for i in sin)}")
    l += ["", "## Pendientes de revisión (no se publican hasta confirmar)"]
    pend = [a for a in avisos if a.bloquea]
    l += [f"- **{nombres[a.proveedor]}**: {a.texto}  \n  `{a.original[:160]}`" for a in pend] or ["- Ninguno"]
    l += ["", "## Avisos (se cargaron, pero conviene mirarlos)"]
    info = [a for a in avisos if not a.bloquea]
    l += [f"- {nombres[a.proveedor]}: {a.texto}" for a in info] or ["- Ninguno"]
    l += ["", "## Cambios contra la carga anterior (mejor costo)"]
    if cambios:
        for c in cambios:
            if c["antes"] is None:
                l.append(f"- Nuevo: {c['producto']} {c['color']}: {c['ahora']}")
            elif c["ahora"] is None:
                l.append(f"- Ya no está: {c['producto']} {c['color']} (antes {c['antes']})")
            else:
                d = c["ahora"] - c["antes"]
                l.append(f"- {'Subió' if d > 0 else 'Bajó'} {abs(d)}: {c['producto']} {c['color']} ({c['antes']} → {c['ahora']})")
    else:
        l.append("- No hay carga anterior para comparar, o no hubo cambios")
    return "\n".join(l) + "\n"


# ---------------------------------------------------------------- PDF minorista
def _miles(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def html_minorista(filas: list[Fila], fecha: date) -> str:
    """Página para celular (283 x 505 pt) con índice por categoría. Se imprime a PDF con Chrome."""
    import html as h
    secciones, indice = [], []
    for cat, _, _, nombre_pdf, agrupada in CATEGORIAS:
        de_cat = [f for f in filas if f.categoria == cat]
        if not de_cat:
            continue
        indice.append(f'<a class="boton" href="#{cat}">{h.escape(nombre_pdf)}</a>')
        partes = [f'<section id="{cat}"><h2>{h.escape(nombre_pdf)}</h2>']
        if cat in NOTAS_CATEGORIA:
            partes.append(f'<p class="nota">{h.escape(NOTAS_CATEGORIA[cat])}</p>')
        renglones = _agrupar_colores(de_cat, "minorista")
        if agrupada:
            grupos = sorted({g for g, _, _, _ in renglones}, key=lambda g: _orden_grupo(cat, g))
            orden = [(g, sorted((r for r in renglones if r[0] == g), key=lambda r: (_num_capacidad(r[1]), r[1], r[2])))
                     for g in grupos]
        else:
            orden = [(None, sorted(renglones, key=lambda r: (r[0].lower(), r[2])))]
        for g, rs in orden:
            if g:
                partes.append(f'<h3>{h.escape(g)}</h3>')
            for grupo, v, p, cs in rs:
                etiqueta = v if g else f"{grupo} {v}".strip()
                colores = f'<div class="colores">{h.escape(", ".join(cs))}</div>' if cs else ""
                partes.append(f'<div class="fila"><div class="izq"><b>{h.escape(etiqueta)}</b>{colores}</div>'
                              f'<div class="precio">U$ {_miles(p)}</div></div>')
        partes.append('<a class="volver" href="#inicio">Volver a las categorías</a></section>')
        secciones.append("".join(partes))
    return f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<title>Lista minorista Todo Apple CABA</title>
<style>
@page {{ size: 283pt 505pt; margin: 16pt 14pt; }}
body {{ font-family: Inter, "Helvetica Neue", Arial, sans-serif; color: #111; background: #fff; font-size: 9pt; margin: 0; }}
h1 {{ font-size: 18pt; margin: 0 0 6pt; }}
.leyenda {{ color: #555; margin: 0 0 12pt; }}
.indice {{ display: grid; grid-template-columns: 1fr 1fr; gap: 6pt; }}
.boton {{ display: block; padding: 7pt 6pt; border: 1px solid #ddd; border-radius: 6pt; color: #111; text-decoration: none; font-weight: 600; text-align: center; }}
section {{ break-before: page; }}
h2 {{ font-size: 16pt; margin: 0 0 4pt; }}
h3 {{ color: #e8590c; font-size: 10.5pt; margin: 10pt 0 2pt; }}
.nota {{ color: #555; margin: 0 0 6pt; }}
.fila {{ display: flex; justify-content: space-between; gap: 8pt; padding: 4pt 0; border-bottom: 1px solid #f0f0f0; break-inside: avoid; }}
.colores {{ color: #888; font-size: 7.5pt; }}
.precio {{ font-weight: 700; white-space: nowrap; }}
.volver {{ display: block; margin-top: 10pt; color: #e8590c; }}
</style></head><body>
<div id="inicio"><h1>Todo Apple CABA</h1>
<p class="leyenda">Precios en dólares, actualizados el {fecha.strftime('%d/%m/%Y')}. Tocá una categoría para ir directo.</p>
<div class="indice">{''.join(indice)}</div></div>
{''.join(secciones)}
</body></html>"""


def pdf_desde_html(html_ruta: Path, pdf_ruta: Path) -> bool:
    """Imprime el HTML a PDF con Chrome sin pantalla, como se hace hoy. Devuelve False si no hay Chrome."""
    import shutil
    import subprocess
    chrome = next((shutil.which(n) for n in ("google-chrome", "chromium", "chromium-browser")
                   if shutil.which(n)), None)
    mac = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if not chrome and mac.exists():
        chrome = str(mac)
    if not chrome:
        return False
    import tempfile
    pdf_ruta.unlink(missing_ok=True)
    # Perfil propio en cada llamada: así dos PDF al mismo tiempo no chocan.
    with tempfile.TemporaryDirectory() as perfil:
        try:
            subprocess.run([chrome, "--headless", "--disable-gpu", "--no-sandbox", "--no-pdf-header-footer",
                            f"--user-data-dir={perfil}", f"--print-to-pdf={pdf_ruta}", html_ruta.resolve().as_uri()],
                           capture_output=True, timeout=120)
        except subprocess.TimeoutExpired:
            pass
    # Chrome a veces termina el PDF pero tarda en cerrarse y devuelve error: vale si el archivo está completo.
    return pdf_ruta.exists() and pdf_ruta.read_bytes()[-1024:].rstrip().endswith(b"%%EOF")
