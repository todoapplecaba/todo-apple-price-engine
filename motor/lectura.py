"""Lectura de las listas de WhatsApp de los proveedores.

Convierte el texto pegado tal cual llega en renglones crudos:
descripción, atributos, precio, precios por cantidad y colores.
No interpreta qué producto es: eso lo hace normalizar.py.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

TACHADO = "\u0336"
VIÑETA = "@@"
SECCION = "##"
NEGRITA = "%%"

RE_PRECIO = re.compile(r"(?:U\$S?|USD|\$)\s*(\d{1,3}(?:\.\d{3})+|\d+)(?![\d.,]*\s?(?:MAH|W\b))", re.I)
RE_CANTIDAD = re.compile(r"^X\s?(\d+)\b", re.I)
RE_ALMACENAMIENTO_INICIO = re.compile(r"^\d+\s?(GB|TB)\b", re.I)


@dataclass
class Renglon:
    seccion: str
    descripcion: str
    atributos: list[str]
    precio: int
    colores: str = ""
    por_cantidad: dict[int, int] = field(default_factory=dict)
    original: str = ""


def _es_emoji(ch: str) -> bool:
    return unicodedata.category(ch) in ("So", "Sk", "Cs") or ch in "\ufe0f\u200d\u20e3"


def limpiar_linea(linea: str) -> str:
    """Saca formato de WhatsApp, letras 'negrita' unicode, tachados y emojis.

    Deja marcas al principio de la línea: @@ viñeta de producto, ## título de
    sección, %% línea entera en negrita (en las listas suelen ser atributos).
    """
    s = linea.strip()
    # Lo tachado es el precio viejo: se descarta entero.
    s = re.sub(r"(.)" + TACHADO, "", s)
    s = s.replace(TACHADO, "")
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("```", "").replace("&#34;", '"').replace("&#39;", "'")
    marca = ""
    sin_espacios = s.lstrip()
    if sin_espacios.startswith("▪"):
        marca = VIÑETA
        s = sin_espacios[1:]
    elif sin_espacios.startswith(("►", "💥")):
        marca = SECCION
        s = sin_espacios[1:]
    elif sin_espacios and _es_emoji(sin_espacios[0]):
        resto = "".join(c for c in sin_espacios if not _es_emoji(c)).replace("*", "").strip()
        letras = [c for c in resto if c.isalpha()]
        if letras and sum(c.isupper() for c in letras) / len(letras) > 0.6:
            marca = SECCION
        else:
            marca = "!!"  # línea con emoji que no es sección: corta el producto anterior
        s = sin_espacios
    s_sin_ast = s.strip()
    if not marca and len(s_sin_ast) > 2 and s_sin_ast.startswith("*") and s_sin_ast.endswith("*"):
        marca = NEGRITA
    s = "".join(" " if _es_emoji(c) and c != "·" else c for c in s)
    s = s.replace("➜", " ").replace("*", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return (marca + s) if s else ""


def _precio(texto: str):
    m = RE_PRECIO.search(texto)
    if not m:
        return None
    return m, int(m.group(1).replace(".", ""))


def _parentesis(texto: str) -> str:
    m = re.search(r"\(([^)]*)\)", texto)
    return m.group(1).strip() if m else ""


class _Item:
    def __init__(self, seccion: str, cabeza: str, original: str):
        self.seccion = seccion
        self.cabeza = cabeza
        self.lineas: list[str] = []
        self.original = [original]


def _cerrar(item: _Item | None, salida: list[Renglon], sin_leer: list[str]) -> None:
    if item is None:
        return
    descripcion = None
    atributos: list[str] = []
    pares: list[dict] = []
    colores_pendientes = ""
    for i, linea in enumerate([item.cabeza] + item.lineas):
        negrita = linea.startswith(NEGRITA)
        texto = linea[len(NEGRITA):] if negrita else linea
        cant = RE_CANTIDAD.match(texto)
        encontrado = _precio(texto)
        if encontrado:
            m, valor = encontrado
            antes, despues = texto[: m.start()], texto[m.end():]
            if cant and int(cant.group(1)) > 1:
                if pares:
                    pares[-1]["cantidad"][int(cant.group(1))] = valor
                continue
            if i == 0:
                descripcion = re.sub(r"[\s\-·—:]+$", "", antes).strip()
            elif descripcion is None:
                descripcion = ""
            colores = _parentesis(despues)
            resto = re.sub(r"\([^)]*\)", " ", despues)
            if not colores and "—" in resto:
                colores, resto = resto.split("—", 1)[1], ""
            extra = resto.strip(" -·—")
            if extra:
                atributos.append(extra)
            pares.append({"precio": valor, "colores": colores or colores_pendientes, "cantidad": {}})
            colores_pendientes = ""
            continue
        if i == 0:
            descripcion = texto
            continue
        par = _parentesis(texto)
        if par and texto.strip().startswith("("):
            sin_color = next((p for p in pares if not p["colores"]), None)
            if sin_color:
                sin_color["colores"] = par
            else:
                colores_pendientes = par
        elif negrita:
            atributos.append(texto)
        else:
            sin_color = next((p for p in pares if not p["colores"]), None)
            if sin_color:
                sin_color["colores"] = texto
            else:
                atributos.append(texto)
    if not pares:
        if descripcion and re.search(r"\d", descripcion):
            sin_leer.append(" | ".join(item.original))
        return
    for p in pares:
        salida.append(
            Renglon(
                seccion=item.seccion,
                descripcion=descripcion or "",
                atributos=list(atributos),
                precio=p["precio"],
                colores=p["colores"],
                por_cantidad=p["cantidad"],
                original=" | ".join(item.original),
            )
        )


def leer_lista(texto: str) -> tuple[list[Renglon], list[str]]:
    """Devuelve (renglones con precio, líneas con producto que no se pudieron leer)."""
    salida: list[Renglon] = []
    sin_leer: list[str] = []
    seccion = ""
    modelo = ""  # formato Kondor: el modelo va como subtítulo
    item: _Item | None = None
    for cruda in texto.splitlines():
        linea = limpiar_linea(cruda)
        if not linea:
            continue
        if linea.startswith(SECCION):
            _cerrar(item, salida, sin_leer)
            item, modelo = None, ""
            seccion = linea[len(SECCION):].strip()
            continue
        if linea.startswith("!!"):
            _cerrar(item, salida, sin_leer)
            item = None
            continue
        if linea.startswith(VIÑETA):
            _cerrar(item, salida, sin_leer)
            item = _Item(seccion, linea[len(VIÑETA):].strip(), cruda.strip())
            continue
        plano = linea[len(NEGRITA):] if linea.startswith(NEGRITA) else linea
        if modelo and RE_ALMACENAMIENTO_INICIO.match(plano) and _precio(plano):
            _cerrar(item, salida, sin_leer)
            item = _Item(seccion, f"{modelo} {plano}", cruda.strip())
            continue
        if modelo and item is None and _precio(plano) and len(plano) < 20:
            item = _Item(seccion, f"{modelo} {plano}", cruda.strip())
            _cerrar(item, salida, sin_leer)
            item = None
            continue
        if item is None or (modelo and not _precio(plano)):
            # Subtítulo de modelo (formato Kondor) o texto suelto.
            if not _precio(plano) and len(plano) <= 40 and re.search(r"[A-Za-z]", plano):
                _cerrar(item, salida, sin_leer)
                item = None
                modelo = plano
            continue
        item.lineas.append(linea)
        item.original.append(cruda.strip())
    _cerrar(item, salida, sin_leer)
    return salida, sin_leer


def es_lista_parcial(texto: str, renglones: list[Renglon]) -> bool:
    """Un adelanto de ofertas ('listas completas abajo') no reemplaza la lista entera."""
    t = unicodedata.normalize("NFKC", texto).upper()
    pistas = ("COMPLETAS ABAJO", "COMPLETA ABAJO", "LISTA COMPLETA MAS TARDE", "LISTA COMPLETA MÁS TARDE")
    return any(p in t for p in pistas)
