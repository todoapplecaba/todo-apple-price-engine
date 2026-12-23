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
from .precios import (RAIZ, Aviso, aplicar_carga, cargar_lista, cargar_reglas, comparar, guardar_estado, leer_estado,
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


def _leer_detalles(carpeta: Path) -> dict[str, dict]:
    """Lo que se sabe de cada mensaje guardado: {"PROVEEDOR-ORDEN": {"hora": "HH:MM:SS", "completa": bool}}."""
    archivo = carpeta / "mensajes.json"
    return json.loads(archivo.read_text(encoding="utf-8")) if archivo.exists() else {}


def _por_hora(mensajes: list[tuple], horas: list[str]) -> list[tuple]:
    """Ordena por hora de WhatsApp, así el último precio es el último que mandó el proveedor.

    Un mensaje sin hora queda detrás del que se cargó justo antes que él."""
    claves, ultima = [], ""
    for h in horas:
        ultima = h or ultima
        claves.append(ultima)
    return [m for _, m in sorted(zip(claves, mensajes), key=lambda x: x[0])]


def mensajes_del_dia(carpeta: Path) -> list[tuple[int, str, dict]]:
    """(proveedor, texto, detalle) de lo ya cargado, en el orden en que vale."""
    detalles = _leer_detalles(carpeta)
    mensajes = [(pid, t, detalles.get(n, {})) for pid, t, n in _entradas_del_dia(carpeta)]
    return _por_hora(mensajes, [d.get("hora", "") for _, _, d in mensajes])


def aplicar_completas(cargas: list, completas: list[bool]) -> None:
    """Si el proveedor reenvió su lista completa, lo que mandó antes ese día en esas categorías deja de valer."""
    for i, (c, completa) in enumerate(zip(cargas, completas)):
        if not completa:
            continue
        categorias = {x.categoria for x in c.costos}
        quedan = {(x.clave, x.color) for x in c.costos}
        salen = set()
        for previa in cargas[:i]:
            if previa.proveedor != c.proveedor or not previa.costos:
                continue
            fuera = [x for x in previa.costos if x.categoria in categorias]
            salen |= {f"{x.grupo} {x.variante} {x.color}".replace("  ", " ") for x in fuera if (x.clave, x.color) not in quedan}
            previa.costos = [x for x in previa.costos if x.categoria not in categorias]
            if not previa.costos:
                previa.avisos = []  # sus pendientes también quedaron viejos
        if salen:
            c.avisos.append(Aviso(c.proveedor, "reenvió la lista completa y estos productos ya no figuran, así que salieron: "
                                  + ", ".join(sorted(salen)), "", False))


def _entradas_del_dia(carpeta: Path) -> list[tuple[int, str, str]]:
    """(proveedor, texto, nombre de archivo) en el orden en que se cargaron ("PROVEEDOR-ORDEN.txt")."""
    if not carpeta.exists():
        return []
    archivos = []
    for f in carpeta.glob("*.txt"):
        m = re.match(r"^(\d+)-(\d+)$", f.stem)
        if m:
            archivos.append((int(m.group(2)), int(m.group(1)), f))
    return [(pid, f.read_text(encoding="utf-8"), f.stem) for _, pid, f in sorted(archivos)]


def procesar(fecha: date, listas: list[tuple[int, str]], datos: Path, reglas: dict | None = None,
             detalles: dict[tuple[int, str], dict] | None = None) -> Path:
    """`detalles`: por (proveedor, texto), la hora de WhatsApp y si es una lista completa reenviada."""
    reglas = reglas or cargar_reglas()
    nombres = {p["id"]: p["nombre"] for p in reglas["proveedores"]}
    fstr = fecha.isoformat()
    # Lo que ya se pegó ese mismo día se suma a lo nuevo: volver a procesar un día con un mensaje
    # nuevo de un proveedor no tiene que borrar los mensajes anteriores (ni los de otros proveedores).
    entradas = datos / "entradas" / fstr
    guardadas = _entradas_del_dia(entradas)
    previas = [(pid, t) for pid, t, _ in guardadas]
    textos_previos = {(pid, t.strip()) for pid, t in previas}
    nuevas = [(pid, t) for pid, t in listas if (pid, t.strip()) not in textos_previos]
    detalles = {(pid, t.strip()): d for (pid, t), d in (detalles or {}).items()}
    guardado = _leer_detalles(entradas)
    todos = guardadas + [(pid, t, f"{pid}-{i}") for i, (pid, t) in enumerate(nuevas, len(previas) + 1)]
    for pid, t, nombre in todos:
        d, antes = detalles.get((pid, t.strip()), {}), guardado.get(nombre, {})
        guardado[nombre] = {"hora": max(antes.get("hora", ""), d.get("hora", "")),  # reenviado: cuenta la última hora
                            "completa": d.get("completa", antes.get("completa", False))}
    ordenados = _por_hora(todos, [guardado[n]["hora"] for _, _, n in todos])
    listas = [(pid, t) for pid, t, _ in ordenados]
    # Catálogo del día para completar la RAM de Samsung (regla del 22/12)
    catalogo = []
    for _, texto in listas:
        for r in leer_lista(texto)[0]:
            res = normalizar(r)
            if res.producto and res.producto.categoria == "samsung" and res.producto.ram:
                catalogo.append(res.producto)
    cargas = [cargar_lista(t, pid, fstr, reglas, catalogo) for pid, t in listas]
    aplicar_completas(cargas, [guardado[n]["completa"] for _, _, n in ordenados])
    cargas = unir_cargas(cargas)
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
    (entradas / "mensajes.json").write_text(json.dumps(guardado, indent=1), encoding="utf-8")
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
