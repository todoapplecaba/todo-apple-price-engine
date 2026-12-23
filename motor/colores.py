"""Colores: separar, traducir y unificar nombres."""
from __future__ import annotations

import re

# Colores conocidos (nombre final). Se buscan primero los de más palabras.
CONOCIDOS = [
    "Star White", "Night Sky", "Mist Blue", "Sky Blue", "Ice Blue", "Light Blue", "Dark Blue",
    "Light Violet", "Light Gray", "Light Gold", "Space Gray", "Space Black", "Jet Black",
    "Midnight Black", "Mocha Brown", "Rose Gold", "Lily Pad", "Sky Teal", "Chroma Teal",
    "Cosmic Red", "Starlight Blue", "Natural Titanium", "Desert Titanium", "Dark Bronze",
    "Black", "White", "Silver", "Blue", "Orange", "Glacier", "Burgundy", "Lavender", "Sage",
    "Pink", "Teal", "Ultramarine", "Natural", "Desert", "Gold", "Golden", "Midnight", "Starlight",
    "Green", "Violet", "Olive", "Navy", "Gray", "Charcoal", "Pistachio", "Blueberry", "Purple",
    "Yellow", "Red", "Titanium", "Blush", "Citrus", "Indigo", "Graphite", "Beige", "Tan",
    "Camuflado", "Celeste", "Arandano", "Cafe", "Esmeralda", "Lima", "Cereza", "Lili Pad",
]

# Traducciones y variantes de escritura que ya se usaron (documento de Juan, sección 2).
ALIAS = {
    "LAVANDA": "Lavender", "CAMUFLADO": "Camo", "GRIS": "Gray", "GRAPHITO": "Graphite", "PISTACHO": "Pistachio", "LIGHTBLUE": "Light Blue", "VIOLETA": "Violet", "ROJO": "Red",
    "DORADO": "Gold", "NEGRA": "Black", "BLANCA": "White", "LAVANDER": "Lavender", "GLACIAR": "Glacier", "STAR": "Star White", "MID": "Midnight",
    "MORADO": "Purple", "YELOW": "Yellow", "NARANJA": "Orange", "LILI PAD": "Lily Pad",
    "GREY": "Gray", "SPACE GREY": "Space Gray", "NEGRO": "Black", "BLANCO": "White",
    "VERDE": "Green", "AZUL": "Blue", "ROSA": "Pink", "SKY": "Sky Blue",
    "SILVER BLUE": "Blue", "SILVERBLUE": "Blue", "WHITESILVER": "White", "WHITE SILVER": "White", "WHITE SILVER": "White",
}

# Colores que se asimilan a otro, pero hay que avisar.
DUDOSOS = {"CHERRY": "Burgundy", "BRONZE": "Dark Bronze", "SPACE": "Space Black"}

_ORDEN = sorted({c.upper(): c for c in CONOCIDOS}.items(), key=lambda kv: -len(kv[0]))
_ALIAS_ORDEN = sorted(ALIAS.items(), key=lambda kv: -len(kv[0]))


def _canonico(token: str) -> tuple[str, str | None]:
    t = re.sub(r"\s+", " ", token).strip(" .-").upper()
    if not t:
        return "", None
    if t in DUDOSOS:
        return DUDOSOS[t], f"color '{token.strip()}' tomado como {DUDOSOS[t]}"
    if t in ALIAS:
        return ALIAS[t], None
    for clave, nombre in _ORDEN:
        if t == clave:
            return nombre, None
    return token.strip().title(), f"color desconocido '{token.strip()}'"


def _partir_espacios(texto: str) -> list[str]:
    """'Star white Night Sky' -> ['Star White', 'Night Sky'] usando la lista de colores."""
    palabras = texto.split()
    salida, i = [], 0
    while i < len(palabras):
        for n in (3, 2, 1):
            pedazo = " ".join(palabras[i : i + n]).upper()
            if len(palabras[i : i + n]) < n:
                continue
            if pedazo in dict(_ORDEN) or pedazo in ALIAS or pedazo in DUDOSOS:
                salida.append(" ".join(palabras[i : i + n]))
                i += n
                break
        else:
            salida.append(palabras[i])
            i += 1
    return salida


_NO_ES_COLOR = re.compile(r"!|^\d+\s?W$|^(CARGADOR|CABLE|ORIGINAL|NUEV[OA]|SELLAD[OA]|CAJA|STOCK|ULTIM[OA])", re.I)


def leer_colores(texto: str) -> tuple[list[str], list[str]]:
    """Devuelve (colores ordenados sin repetir, avisos)."""
    if not texto or not texto.strip():
        return [], []
    t = re.sub(r"\d+\s?%\s?A?\+*", " ", texto)  # batería de los tester: "PINK 87% A"
    t = t.replace("+", " ")
    separado = bool(re.search(r"[/·•,]", t))
    if separado:
        partes = [p for p in re.split(r"[/·•,]", t)]
        # "GREEN/AZULADO" o "VERDE/AZULADO" es un solo color
        partes = [p for p in partes if p.strip().upper() not in ("AZULADO",)]
    else:
        partes = _partir_espacios(t)
    colores, avisos = [], []
    # "Lavander-White" (IP Ricky, 23/12): dos colores conocidos unidos con guión
    partes = [x for p in partes for x in (p.split("-") if "-" in p and _canonico(p)[1]
              and all(not _canonico(y)[1] for y in p.split("-") if y.strip()) else [p])]
    for p in partes:
        if len(p.split()) > 1 and _canonico(p)[1]:
            subpartes = _partir_espacios(p)
            if separado and any(_canonico(x)[1] for x in subpartes):
                subpartes = [p]  # "Galactic Purple" entre separadores: un solo color, aunque no se conozca
        else:
            subpartes = [p]
        for sp in subpartes:
            if _NO_ES_COLOR.search(sp.strip()):
                continue  # "Cargadores 20W Originales!!!": texto del mensaje, no colores
            nombre, aviso = _canonico(sp)
            if not nombre:
                continue
            if aviso:
                avisos.append(aviso)
            if nombre not in colores:
                colores.append(nombre)
    return sorted(colores), avisos
