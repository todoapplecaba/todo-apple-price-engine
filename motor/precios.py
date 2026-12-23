"""Costos, comparación entre proveedores y precios de venta.

Documento de Juan, secciones 1, 3, 4 y 5:
- costo neto = precio publicado - descuento del proveedor (salvo excepciones)
- mejor costo = el costo neto más bajo entre los 8 proveedores, con empates
- mayorista / minorista = mejor costo + ganancia fija según tramo (sin redondeo)
"""
from __future__ import annotations

import json
import re
import statistics
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .colores import leer_colores
from .lectura import Renglon, es_lista_parcial, leer_lista
from .normalizar import RE_USADO, Producto, _sin_tildes, completar_ram, normalizar

RAIZ = Path(__file__).resolve().parent.parent


def cargar_reglas(ruta: Path | None = None) -> dict:
    return json.loads((ruta or RAIZ / "config" / "reglas.json").read_text(encoding="utf-8"))


@dataclass
class Costo:
    """Un producto + color de un proveedor."""
    clave: str
    categoria: str
    grupo: str
    variante: str
    tipo: str
    color: str
    proveedor: int
    publicado: int
    descuento: int
    neto: int
    por_cantidad: dict = field(default_factory=dict)
    fecha: str = ""
    original: str = ""
    solo_cantidad: int = 0  # se vende desde N unidades: va solo a "costo por cantidad", no se compara


@dataclass
class Aviso:
    proveedor: int
    texto: str
    original: str
    bloquea: bool  # True = pendiente de revisión (no se publica); False = solo informativo


@dataclass
class Carga:
    """Resultado de leer la lista de un proveedor en un día."""
    proveedor: int
    fecha: str
    parcial: bool
    costos: list[Costo]
    avisos: list[Aviso]
    ignorados: list[str]


def _proveedor(reglas: dict, pid: int) -> dict:
    for p in reglas["proveedores"]:
        if p["id"] == pid:
            return p
    raise ValueError(f"proveedor {pid} no está en config/reglas.json")


# Colores genéricos que en ese modelo tienen nombre propio (Fiamma, 22/12)
COLOR_POR_MODELO = {
    ("iPhone Duo", "Black"): "Night Sky", ("iPhone Duo", "White"): "Star White",
    ("iPhone 17", "Blue"): "Mist Blue", ("iPhone 17", "Green"): "Sage",
}


def cargar_lista(texto: str, proveedor: int, fecha: str, reglas: dict, catalogo: list[Producto] | None = None) -> Carga:
    prov = _proveedor(reglas, proveedor)
    encabezado = " ".join(l for l in texto.strip().splitlines()[:3]).upper()
    if RE_USADO.search(_sin_tildes(encabezado)):
        # Mensaje entero de usados o seminuevos (Kondor "SEMINUEVOS"): no entra (Fiamma, 22/12)
        return Carga(proveedor, fecha, True, [], [],
                     [f"mensaje de usados o seminuevos: no entra ({texto.strip().splitlines()[0][:60]})"])
    renglones, sin_leer = leer_lista(texto)
    avisos = [Aviso(proveedor, "no se pudo leer el precio de este renglón", s, True) for s in sin_leer]
    ignorados: list[str] = []
    leidos: list[tuple[Renglon, Producto]] = []
    for r in renglones:
        res = normalizar(r)
        if res.ignorado:
            ignorados.append(f"{r.descripcion} ({res.ignorado})")
        elif res.pendiente:
            avisos.append(Aviso(proveedor, res.pendiente, r.original, True))
        else:
            leidos.append((r, res.producto))
    # RAM de Samsung: se compara contra todo lo conocido (esta lista + catálogo)
    conocidos = [p for _, p in leidos] + list(catalogo or [])
    revisados = dict((id(p), motivo) for p, motivo in completar_ram(conocidos))
    costos: list[Costo] = []
    for r, p in leidos:
        motivo = revisados.get(id(p))
        if motivo:
            avisos.append(Aviso(proveedor, motivo, r.original, True))
            continue
        for a in p.avisos:
            avisos.append(Aviso(proveedor, a, r.original, False))
        colores, avisos_color = ([p.color], []) if p.color else leer_colores(r.colores)
        if colores == ["Todos"]:
            colores = []
        colores = sorted({COLOR_POR_MODELO.get((p.grupo, c), c) for c in colores})
        for a in avisos_color:
            avisos.append(Aviso(proveedor, a, r.original, False))
        exento = p.tipo in prov["excepciones"]
        descuento = 0 if exento else prov["descuento"]
        # Regla del 23/12 (Fiamma): los precios por cantidad (x3, x5, x10...) no se usan nunca; vale el de
        # 1 unidad. Si un producto solo trae precio por cantidad, no se inventa el unitario: queda pendiente.
        cantidad: dict = {}
        minimo = next((int(a.split()[1]) for a in r.atributos if a.startswith("MINIMO ")), 0)
        if minimo:
            avisos.append(Aviso(proveedor, f"{p.grupo} {p.variante}: solo trae precio por {minimo} unidades y los "
                                "precios por cantidad no se usan. Queda pendiente", r.original, True))
            continue
        for color in colores or ["Todos"]:
            costos.append(Costo(p.clave, p.categoria, p.grupo, p.variante, p.tipo, color, proveedor,
                                r.precio, descuento, r.precio - descuento, cantidad, fecha, r.original, minimo))
    # Mismo producto y color con dos precios distintos en la misma lista: no se adivina.
    vistos: dict[tuple[str, str], list[Costo]] = {}
    for c in costos:
        vistos.setdefault((c.clave, c.color), []).append(c)
    finales = []
    for (clave, color), lista in vistos.items():
        if clave.split("|")[1].startswith("COD:") and len({c.grupo for c in lista}) > 1:
            # Mismo código de Apple con dos descripciones distintas: seguramente un error de tipeo
            avisos.append(Aviso(proveedor, f"el código {clave.split(':')[1]} aparece en productos distintos "
                                f"({' / '.join(sorted({c.grupo for c in lista}))}). Queda fuera hasta confirmar",
                                " || ".join(c.original for c in lista), True))
            continue
        precios = sorted({c.publicado for c in lista})
        if len(precios) > 1 and lista[0].categoria == "watch":
            # Mismo reloj y color de caja con otra malla: se compara el más barato
            barato = min(lista, key=lambda c: c.publicado)
            avisos.append(Aviso(proveedor, f"{barato.grupo} {barato.variante} {color}: hay varias mallas a precios "
                                f"distintos ({', '.join(map(str, precios))}); se tomó el más barato",
                                " || ".join(c.original for c in lista), False))
            finales.append(barato)
            continue
        if len(precios) > 1:
            # Regla del 22/12 (Fiamma): si el precio cambia en el día, vale el último que pasaron.
            ultimo = lista[-1]
            anteriores = ", ".join(str(c.publicado) for c in lista[:-1] if c.publicado != ultimo.publicado)
            avisos.append(Aviso(proveedor, f"{ultimo.grupo} {ultimo.variante} {color}: aparece con precios distintos; "
                                f"se tomó el último ({ultimo.publicado}, antes {anteriores})",
                                " || ".join(c.original for c in lista), False))
            lista = [ultimo] + [c for c in lista[:-1] if c.publicado == ultimo.publicado]
        # Mismo precio repetido (por ejemplo, un mensaje de ofertas por cantidad): se juntan las cantidades
        cantidades = {}
        for c in lista:
            cantidades.update(c.por_cantidad)
        lista[0].por_cantidad = cantidades
        finales.append(lista[0])
    return Carga(proveedor, fecha, es_lista_parcial(texto, renglones), finales, avisos, ignorados)


def ganancia(costo: int, tramos: list[list[int]]) -> int:
    g = tramos[0][1]
    for desde, valor in tramos:
        if costo >= desde:
            g = valor
    return g


@dataclass
class Fila:
    clave: str
    categoria: str
    grupo: str
    variante: str
    tipo: str
    color: str
    costos: dict[int, int]           # proveedor -> costo neto
    mejor: int
    donde: list[int]
    mayorista: int
    minorista: int
    por_cantidad: dict = field(default_factory=dict)


def comparar(estado: dict[int, list[Costo]], reglas: dict, excluir: set[tuple[int, str, str]] | None = None
             ) -> tuple[list[Fila], list[Aviso]]:
    """estado: proveedor -> sus costos vigentes. Devuelve filas de venta y avisos de precios dudosos."""
    excluir = excluir or set()
    por_clave: dict[tuple[str, str], list[Costo]] = {}
    solo_cantidad: dict[tuple[str, str], dict] = {}
    for pid, costos in estado.items():
        for c in costos:
            if (pid, c.clave, c.color) in excluir:
                continue
            if c.solo_cantidad:
                solo_cantidad.setdefault((c.clave, c.color), {}).update(c.por_cantidad)
                continue
            por_clave.setdefault((c.clave, c.color), []).append(c)
    # "Todos" (sin color) de un proveedor se compara con cada color de los demás
    filas: list[Fila] = []
    avisos: list[Aviso] = []
    limite = reglas.get("diferencia_sospechosa", 0.2)
    for (clave, color), lista in sorted(por_clave.items()):
        costos = {c.proveedor: c.neto for c in lista}
        if len(costos) >= 3:
            mediana = statistics.median(costos.values())
            for pid, v in list(costos.items()):
                # Solo se frena un precio muy BAJO: uno muy alto nunca es el que se usa (gana el más barato)
                if (mediana - v) / mediana > limite:
                    c = next(x for x in lista if x.proveedor == pid)
                    avisos.append(Aviso(pid, f"{c.grupo} {c.variante} {color}: {v} es muy distinto al resto de los "
                                        f"proveedores (mediana {mediana:.0f}). Queda fuera hasta confirmar",
                                        c.original, True))
                    del costos[pid]
        if not costos:
            continue
        mejor = min(costos.values())
        donde = sorted(p for p, v in costos.items() if v == mejor)
        c0 = lista[0]
        fijo = reglas["ganancia_fija_minorista"].get(c0.tipo)
        mayorista = mejor + ganancia(mejor, reglas["margen_mayorista"])
        minorista = mejor + (fijo if fijo is not None else ganancia(mejor, reglas["margen_minorista"]))
        cantidad = next((x.por_cantidad for x in lista if x.proveedor in donde and x.por_cantidad), {})
        extra = solo_cantidad.get((clave, color)) or solo_cantidad.get((clave, "Todos")) or {}
        cantidad = dict(cantidad)
        for n, v in extra.items():
            if v < mejor:
                cantidad[n] = min(v, cantidad.get(n, v))
        filas.append(Fila(clave, c0.categoria, c0.grupo, c0.variante, c0.tipo, color, costos, mejor, donde,
                          mayorista, minorista, cantidad))
    return filas, avisos


# ---------------------------------------------------------------- estado entre días
def leer_estado(carpeta: Path, antes_de: str | None = None) -> dict[int, list[Costo]]:
    """Estado de precios vigente antes de una fecha (para poder volver a procesar un día corregido)."""
    estados = sorted((carpeta / "estados").glob("*.json"))
    if antes_de:
        estados = [e for e in estados if e.stem < antes_de]
    if not estados:
        return {}
    datos = json.loads(estados[-1].read_text(encoding="utf-8"))
    return {int(pid): [Costo(**c) for c in lista] for pid, lista in datos.items()}


def guardar_estado(carpeta: Path, estado: dict[int, list[Costo]], fecha: str) -> None:
    (carpeta / "estados").mkdir(parents=True, exist_ok=True)
    datos = {str(pid): [asdict(c) for c in lista] for pid, lista in sorted(estado.items())}
    (carpeta / "estados" / f"{fecha}.json").write_text(json.dumps(datos, ensure_ascii=False, indent=1),
                                                       encoding="utf-8")


def aplicar_carga(estado: dict[int, list[Costo]], carga: Carga) -> list[str]:
    """Reemplaza los precios del proveedor. Si la lista es parcial, solo actualiza lo que vino.

    Devuelve los productos que ya no figuran (se sacan de ese proveedor, se asume sin stock).
    """
    anteriores = estado.get(carga.proveedor, [])
    # Algunos proveedores (Kondor) mandan un mensaje por categoría: lo que llegó hoy
    # reemplaza solo las categorías que trae; las demás quedan como estaban.
    categorias = {c.categoria for c in carga.costos}
    otras = [c for c in anteriores if c.categoria not in categorias]
    anteriores = [c for c in anteriores if c.categoria in categorias]
    if carga.parcial:
        nuevos = {(c.clave, c.color) for c in carga.costos}
        estado[carga.proveedor] = otras + [c for c in anteriores if (c.clave, c.color) not in nuevos] + carga.costos
        return []
    claves_nuevas = {(c.clave, c.color) for c in carga.costos}
    salieron = sorted({f"{c.grupo} {c.variante} {c.color}".replace("  ", " ")
                       for c in anteriores if (c.clave, c.color) not in claves_nuevas})
    estado[carga.proveedor] = otras + list(carga.costos)
    return salieron


_RED = re.compile(r"\s+\b([45]G)\b", re.I)
_MEMORIA = re.compile(r"\s+\d+/\d+\s?(GB|TB)\b.*$", re.I)


def unificar_5g(cargas: list[Carga]) -> None:
    """Xiaomi: unos proveedores escriben "5G" y otros no.

    Se unen solo cuando el modelo existe en una única versión: si algún proveedor
    lista el mismo modelo con y sin 5G, o en 4G, quedan separados."""
    versiones: dict[str, set[str]] = {}
    por_prov: dict[tuple[int, str], set[str]] = {}
    for c in (c for carga in cargas for c in carga.costos if c.categoria == "xiaomi"):
        red = (_RED.search(c.grupo).group(1).upper() if _RED.search(c.grupo) else "")
        modelo = _MEMORIA.sub("", _RED.sub("", c.grupo)).upper()
        versiones.setdefault(modelo, set()).add(red)
        por_prov.setdefault((c.proveedor, modelo), set()).add(red)
    dudosos = {m for (_, m), redes in por_prov.items() if len(redes) > 1}
    for carga in cargas:
        for c in carga.costos:
            if c.categoria != "xiaomi" or _RED.search(c.grupo):
                continue
            modelo = _MEMORIA.sub("", c.grupo).upper()
            if versiones.get(modelo) != {"", "5G"} or modelo in dudosos:
                continue
            largo = len(_MEMORIA.sub("", c.grupo))
            nuevo = c.grupo[:largo] + " 5G" + c.grupo[largo:]
            c.clave = c.clave.replace(f"|{c.grupo.upper()}|", f"|{nuevo.upper()}|")
            carga.avisos.append(Aviso(c.proveedor, f"no decía 5G; se comparó con {nuevo}, que es la única versión "
                                      "que listan los demás", c.original, False))
            c.grupo = nuevo


def unir_cargas(cargas: list[Carga]) -> list[Carga]:
    """Un proveedor puede mandar varios mensajes el mismo día (Kondor manda uno por categoría)."""
    por_prov: dict[int, Carga] = {}
    for c in cargas:
        if c.proveedor in por_prov:
            u = por_prov[c.proveedor]
            u.costos += c.costos
            u.avisos += c.avisos
            u.ignorados += c.ignorados
            u.parcial = u.parcial and c.parcial
        else:
            por_prov[c.proveedor] = c
    # Mismo producto y color en dos mensajes del mismo proveedor: vale el último (regla del 22/12)
    for u in por_prov.values():
        ultimo: dict[tuple[str, str], Costo] = {}
        for c in u.costos:
            previo = ultimo.pop((c.clave, c.color), None)
            if previo and previo.publicado != c.publicado:
                u.avisos.append(Aviso(u.proveedor, f"{c.grupo} {c.variante} {c.color}: vino en dos mensajes; "
                                      f"se tomó el último ({c.publicado}, antes {previo.publicado})",
                                      c.original, False))
            ultimo[(c.clave, c.color)] = c
        u.costos = list(ultimo.values())
    return list(por_prov.values())
