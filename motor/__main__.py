"""Uso:

    python -m motor --fecha 2026-12-21 2=listas/yoni.txt 5=listas/cesar.txt 3=listas/kondor_iphone.txt 3=listas/kondor_airpods.txt

Cada lista va como NÚMERO_DE_PROVEEDOR=archivo (el número es el del orden fijo 1 a 8).
Un proveedor puede tener varios archivos el mismo día. Los proveedores que no mandan
lista conservan sus últimos precios.

Genera en datos/salidas/FECHA/:
    Lista mayorista FECHA.txt, Lista minorista FECHA.txt, Lista minorista FECHA.pdf, costos.csv, reporte.md
y guarda el historial en datos/historial/FECHA.json. Nada se envía a ningún lado.
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import date
from pathlib import Path

from .lectura import leer_lista
from .normalizar import normalizar
from .precios import (RAIZ, aplicar_carga, cargar_lista, cargar_reglas, comparar, guardar_estado, leer_estado,
                      unificar_5g, unir_cargas)
from .salidas import html_minorista, lista_whatsapp, pdf_desde_html, planilla_costos, reporte


def _cambios(anterior: list[dict], filas) -> list[dict]:
    antes = {(f["producto"], f["color"]): f["mejor"] for f in anterior}
    ahora = {(f"{x.grupo} {x.variante}".strip(), x.color): x.mejor for x in filas}
    salida = []
    for k in sorted(set(antes) | set(ahora)):
        a, b = antes.get(k), ahora.get(k)
        if a != b:
            salida.append({"producto": k[0], "color": k[1], "antes": a, "ahora": b})
    return salida


def _entradas_del_dia(carpeta: Path) -> list[tuple[int, str]]:
    """Mensajes pegados ese día, en el orden en que se cargaron ("PROVEEDOR-ORDEN.txt")."""
    if not carpeta.exists():
        return []
    archivos = []
    for f in carpeta.glob("*.txt"):
        m = re.match(r"^(\d+)-(\d+)$", f.stem)
        if m:
            archivos.append((int(m.group(2)), int(m.group(1)), f))
    return [(pid, f.read_text(encoding="utf-8")) for _, pid, f in sorted(archivos)]


def procesar(fecha: date, listas: list[tuple[int, str]], datos: Path, reglas: dict | None = None) -> Path:
    reglas = reglas or cargar_reglas()
    nombres = {p["id"]: p["nombre"] for p in reglas["proveedores"]}
    fstr = fecha.isoformat()
    # Lo que ya se pegó ese mismo día se suma a lo nuevo: volver a procesar un día con un mensaje
    # nuevo de un proveedor no tiene que borrar los mensajes anteriores (ni los de otros proveedores).
    entradas = datos / "entradas" / fstr
    previas = _entradas_del_dia(entradas)
    textos_previos = {(pid, t.strip()) for pid, t in previas}
    nuevas = [(pid, t) for pid, t in listas if (pid, t.strip()) not in textos_previos]
    listas = previas + nuevas
    # Catálogo del día para completar la RAM de Samsung (regla del 22/12)
    catalogo = []
    for _, texto in listas:
        for r in leer_lista(texto)[0]:
            res = normalizar(r)
            if res.producto and res.producto.categoria == "samsung" and res.producto.ram:
                catalogo.append(res.producto)
    cargas = unir_cargas([cargar_lista(t, pid, fstr, reglas, catalogo) for pid, t in listas])
    unificar_5g(cargas)
    estado = leer_estado(datos, antes_de=fstr)
    info = []
    for c in cargas:
        salieron = aplicar_carga(estado, c)
        info.append({"proveedor": c.proveedor, "parcial": c.parcial, "renglones": len(c.costos), "salieron": salieron})
    filas, avisos_precio = comparar(estado, reglas)
    avisos = [a for c in cargas for a in c.avisos] + avisos_precio

    carpeta = datos / "salidas" / fstr
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / f"Lista mayorista {fstr}.txt").write_text(lista_whatsapp(filas, fecha, "mayorista"), encoding="utf-8")
    (carpeta / f"Lista minorista {fstr}.txt").write_text(lista_whatsapp(filas, fecha, "minorista"), encoding="utf-8")
    planilla_costos(filas, nombres, carpeta / "costos.csv")
    html = carpeta / f"Lista minorista {fstr}.html"
    html.write_text(html_minorista(filas, fecha), encoding="utf-8")
    pdf_desde_html(html, carpeta / f"Lista minorista {fstr}.pdf")

    hist = datos / "historial"
    hist.mkdir(parents=True, exist_ok=True)
    previos = sorted(p for p in hist.glob("*.json") if p.stem < fstr)
    # Las listas pegadas se guardan tal cual: los proveedores no guardan las anteriores
    entradas.mkdir(parents=True, exist_ok=True)
    for i, (pid, texto) in enumerate(nuevas, len(previas) + 1):
        (entradas / f"{pid}-{i}.txt").write_text(texto, encoding="utf-8")  # nunca se pisa una anterior
    anterior = json.loads(previos[-1].read_text(encoding="utf-8")) if previos else []
    actual = [{"producto": f"{x.grupo} {x.variante}".strip(), "color": x.color, "mejor": x.mejor,
               "donde": [nombres[i] for i in x.donde], "mayorista": x.mayorista, "minorista": x.minorista}
              for x in filas]
    (hist / f"{fstr}.json").write_text(json.dumps(actual, ensure_ascii=False, indent=1), encoding="utf-8")
    (carpeta / "reporte.md").write_text(reporte(fecha, info, avisos, _cambios(anterior, filas) if previos else [],
                                                nombres), encoding="utf-8")
    guardar_estado(datos, estado, fstr)
    return carpeta


def main() -> None:
    ap = argparse.ArgumentParser(description="Motor de listas de precios Todo Apple CABA")
    ap.add_argument("--fecha", required=True, help="AAAA-MM-DD")
    ap.add_argument("--datos", default=str(RAIZ / "datos"), help="carpeta de estado, historial y salidas")
    ap.add_argument("listas", nargs="+", help="NUMERO_PROVEEDOR=archivo.txt")
    a = ap.parse_args()
    listas = []
    for item in a.listas:
        pid, ruta = item.split("=", 1)
        listas.append((int(pid), Path(ruta).read_text(encoding="utf-8")))
    carpeta = procesar(date.fromisoformat(a.fecha), listas, Path(a.datos))
    print(f"Listo. Revisá {carpeta}/reporte.md antes de usar las listas.")


if __name__ == "__main__":
    main()
