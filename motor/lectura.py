"""Lectura de las listas de WhatsApp de los proveedores.

Convierte el texto pegado tal cual llega en renglones crudos:
descripción, atributos, precio, precios por cantidad y colores.
No interpreta qué producto es: eso lo hace normalizar.py.
"""
from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass, field

TACHADO = "\u0336"
VIÑETA = "@@"
SECCION = "##"
NEGRITA = "%%"

RE_PRECIO = re.compile(r"(?:US\$|U\$S?|USD|\$)\s*(\d{1,3}(?:\.\d{3})+|\d+)(?![\d.,]*\s?(?:MAH|W\b))", re.I)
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
    s = re.sub(r"[\u200b-\u200f\u2060-\u2064\ufeff\u00ad]", "", linea).strip()  # caracteres invisibles
    # Lo tachado es el precio viejo: se descarta entero.
    s = re.sub(r"(.)" + TACHADO, "", s)
    s = s.replace(TACHADO, "")
    s = unicodedata.normalize("NFKC", s)
    s = html.unescape(s.replace("```", "")).replace("”", '"').replace("“", '"')
    # Kondor (23/12): "Burgundy (x3 U$ 1.430 - x5 U$ 1.425)". Los precios por cantidad no se usan
    # (Fiamma, 23/12) y entre paréntesis se leían como colores.
    s = re.sub(r"\((?=[^)]*\bX\s?\d)(?=[^)]*(?:U\$|USD|\$))[^)]*\)", " ", s, flags=re.I)
    if re.fullmatch(r"[\W_]*(NUEVAS? REBAJAS|SUPER INGRESOS?|\+ ?CELL)[\W_]*", unicodedata.normalize("NFKC", s).upper()):
        return ""  # carteles de Kondor que no son secciones
    # Formato Di Electronics: el precio es un número solo en negrita ("X1 *20* / X10 *19*").
    s = re.sub(r"\bX\s?(\d+)\s+\*\s?(\d{1,5})\s?\*(?![\w*])",
               lambda m: f"USD {m.group(2)}" if m.group(1) == "1" else f"USD {m.group(2)} x{m.group(1)}", s, flags=re.I)
    s = re.sub(r"(?<![\w*])\*\s?(\d{1,5})\s?\*(?![\w*])", r"USD \1", s)
    # Formato Belgrano: "* - 5x u$ 145" (cantidad antes del precio) y "*Oferton*"
    s = re.sub(r"\b(\d+)\s?x\s*(U\$S?|USD|\$)\s?(\d+)", lambda m: f"{m.group(2)} {m.group(3)}" + ("" if m.group(1) == "1" else f" X{m.group(1)}"), s, flags=re.I)
    s = re.sub(r"\*?OFERT[OÓ]N\*?[!❗]*", "", s, flags=re.I)
    marca = ""
    sin_espacios = s.lstrip()
    if sin_espacios.startswith("*") and len(sin_espacios) > 1 and _es_emoji(sin_espacios.lstrip("* ")[0:1] or "a"):
        sin_espacios = sin_espacios.lstrip("* ")  # "*💻 MACBOOK*": título en negrita con emoji
    if sin_espacios.startswith("▪"):
        marca = VIÑETA
        s = sin_espacios[1:]
    elif sin_espacios.startswith(("►", "💥")):
        marca = SECCION
        s = sin_espacios[1:]
    elif sin_espacios and _es_emoji(sin_espacios[0]) and RE_PRECIO.search(unicodedata.normalize("NFKC", sin_espacios)):
        marca = VIÑETA  # formato Coral: "🔥 *Producto* - *US$810*"
        s = "".join(c for c in sin_espacios if not _es_emoji(c))
    elif sin_espacios and _es_emoji(sin_espacios[0]) and re.search(r"[—-]\s*NUEV[OA]S\s+EN\s+CAJA", sin_espacios.upper()):
        marca = SECCION  # Kondor: "⌚ APPLE WATCH — Nuevos en caja sellada"
        s = re.split(r"\s[—-]\s", "".join(c for c in sin_espacios if not _es_emoji(c)), maxsplit=1)[0]
    elif sin_espacios and _es_emoji(sin_espacios[0]):
        resto = "".join(c for c in sin_espacios if not _es_emoji(c)).replace("*", "").strip()
        letras = [c for c in resto if c.isalpha()]
        if letras and sum(c.isupper() for c in letras) / len(letras) > 0.6:
            marca = SECCION
        else:
            marca = "~~"  # "📱 iPhone 18 Pro": subtítulo de modelo (formato IP Ricky); corta el producto anterior
        s = sin_espacios
    s_sin_ast = s.strip()
    if not marca and len(s_sin_ast) > 2 and s_sin_ast.startswith("*") and s_sin_ast.endswith("*"):
        letras = [c for c in s_sin_ast if c.isalpha()]
        if len(letras) >= 6 and sum(c.isupper() for c in letras) / len(letras) > 0.8 and not RE_PRECIO.search(s_sin_ast):
            marca = SECCION  # "*PRODUCTOS APPLE ENTREGA INMEDIATA*"
        else:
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


RE_CODIGO = re.compile(r"\(([A-Z0-9]{4,6}(?:LL|LS|LW|LZ|AM|CH|LE|ZP|W|J|LA)?/A)\)")
RE_DESDE_X = re.compile(r"^X\s?(\d+)\s*[–—-]\s*(?:USD|U\$S?|US\$|\$)\s*(\d+(?:[.,]\d+)?)", re.I)
RE_TEXTO_SUELTO = re.compile(r"CONSULT|DISPONIBILIDAD|CONFIRMAR|ENTREGA|GARANT|PEDIDOS|PRECIOS|STOCK|HORARIO", re.I)
RE_CANT_EXTRA = re.compile(r"(?:U\$S?|USD|US\$|\$)\s*(\d{1,3}(?:\.\d{3})+|\d+)\s*(?:C\s?/?\s?U\s*)?X\s?(\d+)", re.I)


def _cerrar(item: _Item | None, salida: list[Renglon], sin_leer: list[str]) -> None:
    if item is None:
        return
    # Formato Coral: un reloj por línea debajo del modelo ("- Black Aluminum / Black Sport Band M/L (MJEL4LS/A)")
    if "WATCH" in item.cabeza.upper() and _precio(item.cabeza) and item.lineas and all(
            RE_CODIGO.search(l) for l in item.lineas):
        m, valor = _precio(item.cabeza)
        base = re.sub(r"[\s\-·—:]+$", "", item.cabeza[: m.start()]).strip()
        for l in item.lineas:
            salida.append(Renglon(item.seccion, f"{base} {l.lstrip('-• ').strip()}", [], valor, "", {},
                                  " | ".join(item.original)))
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
            final = re.search(r"^\s*X\s?(\d+)\s*$", despues, re.I)
            if i > 0 and final and int(final.group(1)) > 1 and pares:
                pares[-1]["cantidad"][int(final.group(1))] = valor  # "US$920 X5" en su propia línea
                continue
            if final:
                despues = ""
            cantidades = {int(x): int(v.replace(".", "")) for v, x in RE_CANT_EXTRA.findall(despues) if int(x) > 1}
            despues = RE_CANT_EXTRA.sub(" ", despues)
            despues = re.sub(r"^\s*X\s?1\b", " ", despues, flags=re.I).replace("/", " ") if cantidades else despues
            if i == 0:
                descripcion = re.sub(r"[\s\-·—:]+$", "", antes).strip()
            elif descripcion is None:
                descripcion = ""
            previo = antes.strip(" -•·—:()") if i > 0 else ""
            if re.fullmatch(r"X\s?\d+", previo, re.I):
                previo = ""  # "X1 USD 400": cantidad, no color
            colores = _parentesis(despues) or previo  # "Glacier *USD 1370*": color antes del precio
            resto = re.sub(r"\([^)]*\)", " ", despues)
            if not colores and "|" in resto:
                colores, resto = resto.split("|", 1)[1].replace(" . ", " / "), resto.split("|", 1)[0]
                partes = [c.strip() for c in colores.split("/") if c.strip()]
                if partes and all(re.search(r"\bESPA[ÑN]OL\b", c, re.I) for c in partes):
                    # "Blush Español . Silver Español": el teclado va en el producto, no en el color
                    colores = re.sub(r"\s*\bESPA[ÑN]OL\b", "", colores, flags=re.I)
                    atributos.append("TECLADO ESPAÑOL")
            if not colores and "—" in resto:
                colores, resto = resto.split("—", 1)[1], ""
            if re.search(r"\[TECLADO\s+ESP", colores, re.I):
                colores = re.sub(r"\[TECLADO\s+ESP[^\]]*\]", "", colores, flags=re.I)
                atributos.append("TECLADO ESPAÑOL")
            extra = resto.strip(" -·—/")
            if extra:
                atributos.append(extra)
            pares.append({"precio": valor, "colores": colores or colores_pendientes, "cantidad": cantidades,
                          "lineas_color": 0})
            colores_pendientes = ""
            continue
        if i == 0:
            descripcion = texto.strip(" -—·:")
            continue
        texto = texto.lstrip("-• ").strip()
        if RE_TEXTO_SUELTO.search(texto):
            continue  # "Consultar disponibilidad antes de confirmar."
        if re.match(r"^MODELO\b", texto, re.I):
            continue  # "Modelo (MFHP4LL/A)": código, no color
        par = _parentesis(texto)
        if par and texto.startswith("(") and not RE_CODIGO.search(texto):
            sin_color = next((p for p in pares if not p["colores"]), None)
            if sin_color:
                sin_color["colores"] = par
            else:
                colores_pendientes = par
        elif negrita:
            atributos.append(texto)
        else:
            texto = RE_CODIGO.sub(" ", texto).strip()
            from .colores import leer_colores
            conocidos, desconocidos = leer_colores(texto)
            if len(texto.split()) >= 4 and len(desconocidos) > len(conocidos) - len(desconocidos):
                continue  # frase suelta ("LO QUE QUEDA DE PLAYSTATION..."), no un color
            sin_color = next((p for p in pares if not p["colores"]), None)
            ultimo = pares[-1] if pares else None
            if sin_color:
                sin_color["colores"] = texto
                sin_color["lineas_color"] = 1
            elif ultimo and ultimo["lineas_color"]:
                if len(desconocidos) > len(conocidos) - len(desconocidos):
                    continue  # tampoco suma colores que no se reconocen
                ultimo["colores"] += " / " + texto  # formato Coral: un color por línea
                ultimo["lineas_color"] += 1
            else:
                atributos.append(texto)
    if not pares:
        if descripcion and re.search(r"\d", descripcion):
            sin_leer.append(" | ".join(item.original))
        return
    descripcion = (descripcion or "").strip(" -–—·:")
    for p in pares:
        desc_p, p["colores"] = _separar_color(descripcion, p["colores"])
        salida.append(
            Renglon(
                seccion=item.seccion,
                descripcion=desc_p,
                atributos=list(atributos),
                precio=p["precio"],
                colores=p["colores"],
                por_cantidad=p["cantidad"],
                original=" | ".join(item.original),
            )
        )


def _es_producto_nuevo(plano: str) -> bool:
    from .colores import leer_colores
    antes = re.split(r"US\$|U\$S?|USD|\$", plano, maxsplit=1, flags=re.I)[0]
    palabras = re.findall(r"[A-Za-zÀ-ÿ]{2,}", antes)
    if len(palabras) < 4:
        return False
    conocidos, desconocidos = leer_colores(antes)
    return len(desconocidos) > len(conocidos) - len(desconocidos)


def _separar_color(descripcion: str, colores: str) -> tuple[str, str]:
    """"128GB BLACK" o "16GB / 512GB / Silver MDH74LL/A": el color viene pegado a la descripción."""
    from .colores import leer_colores
    d = descripcion
    if "WATCH" not in d.upper():  # en los relojes el código identifica el modelo y se deja
        d = re.sub(r"\s*(?<!\()\b[A-Z][A-Z0-9]{4}(?:LL|LW|LS|LZ|AM|CH|LE|ZP|LA)/A\b(?!\))", "", d).strip()
    if colores:
        return d, colores
    for patron in (r"^(.*\d\s?(?:GB|TB))\s+([A-Za-z][A-Za-z \-]*)$", r"^(.*)\s/\s*([A-Za-z][A-Za-z ]*)$"):
        m = re.match(patron, d, re.I)
        if m:
            texto = re.sub(r"\s+-\s+", " / ", m.group(2))  # "BLUE - ORANGE"
            conocidos, desconocidos = leer_colores(texto)
            if conocidos and not desconocidos:
                return m.group(1).strip(" /"), texto
    return d, colores


RE_SOLO_PRECIO = re.compile(r"^\s*(?:U\$S?|\$)\s?\d", re.I)
RE_COD_APPLE = re.compile(r"\b[A-Z0-9]{5}(?:LL|LW|LS|LZ|AM|CH|LE|ZP|LA|E)/A\b")


def _sin_emojis(texto: str) -> str:
    return re.sub(r"\s+", " ", "".join(c for c in texto if not _es_emoji(c))).strip()


def _formato_bloques(texto: str) -> str | None:
    """Formato Gabriel: título con emoji, debajo código/color o especificación, y el precio solo
    en otra línea ("U$ 750"). Se reescribe como "▪ producto – precio | colores", que ya se lee.
    Devuelve None si la lista no tiene ese formato."""
    lineas = texto.splitlines()
    solo_precio = [i for i, l in enumerate(lineas) if RE_SOLO_PRECIO.match(l)]
    if len(solo_precio) < 5:
        return None

    def bajo_titulo(i: int) -> bool:  # la línea de arriba es un título con emoji o "CÓDIGO - color"
        arriba = next((lineas[j].strip() for j in range(i - 1, -1, -1) if lineas[j].strip()), "")
        return bool(arriba) and (_es_emoji(arriba[0]) or bool(RE_COD_APPLE.search(arriba))
                                 or not RE_PRECIO.search(arriba) and not arriba.startswith(("▔", "*", "`")))
    if sum(bajo_titulo(i) for i in solo_precio) < 0.8 * len(solo_precio) or "▔" in texto:
        return None  # Kondor también tiene precios solos en una línea, pero separa con "▔▔▔"
    from .colores import leer_colores
    bloques: list[list[str]] = []  # cada bloque: [título, líneas...]; "" marca línea en blanco
    for l in lineas:
        crudo = l.strip()
        if not crudo:
            bloques.append([""])
            continue
        if _es_emoji(crudo[0]) or (crudo.startswith("*") and len(crudo) > 1 and _es_emoji(crudo.lstrip("* ")[0:1] or "a")):
            bloques.append([_sin_emojis(crudo).replace("*", "")])
        elif bloques and bloques[-1][0]:
            bloques[-1].append(crudo.replace("*", ""))
        else:
            bloques.append(["", crudo])
    salida, prefijo = [], ""
    for i, bloque in enumerate(bloques):
        titulo, resto = re.sub(r"\s*NEW!*", "", bloque[0], flags=re.I).strip(), bloque[1:]
        if not titulo:
            if not resto:
                prefijo = ""  # una línea en blanco corta el grupo ("RAYBAN META (GEN 3)")
            salida.extend(resto)
            continue
        if not resto:
            siguiente = bloques[i + 1] if i + 1 < len(bloques) else [""]
            prefijo = titulo if siguiente[0] else ""  # título de grupo pegado a sus productos
            continue
        nombre = titulo
        if prefijo and prefijo.split()[0].upper() not in titulo.upper():
            nombre = f"{prefijo} {titulo}"
        es_reloj = "WATCH" in nombre.upper()
        colores, specs, filas = [], [], []
        for l in resto:
            if RE_SOLO_PRECIO.match(l):
                filas.append((l, None))
                continue
            codigo = RE_COD_APPLE.search(l)
            sin_cod = RE_COD_APPLE.sub("", l).strip(" -")
            m_precio = re.search(r"(?:U\$S?|\$)\s?\d", sin_cod)
            texto_color = re.sub(r"\((?:INGL[EÉ]S|ESPA[ÑN]OL)\)", "", sin_cod[:m_precio.start()] if m_precio else sin_cod, flags=re.I).strip()
            teclado = " (Español)" if re.search(r"ESPA[ÑN]OL", l, re.I) else ""
            conocidos, desconocidos = leer_colores(texto_color)
            es_color = bool(conocidos) and not desconocidos
            if m_precio:  # "MXK53AM/A - White U$ 100": variante con su propio precio
                filas.append((sin_cod[m_precio.start():], (texto_color if es_color else "", teclado + ("" if es_color else " " + texto_color))))
            elif es_color:
                colores.append(texto_color + teclado)
                if es_reloj and codigo:
                    specs.append(f"({codigo.group(0)})")
            else:
                specs.append((f"({codigo.group(0)}) " if es_reloj and codigo else "") + sin_cod)
        if es_reloj and len(specs) > 1 and len(filas) == 1:
            # Dos malla/caja distintas al mismo precio: una fila por cada una
            for sp in specs:
                salida.append(f"▪ {nombre} {sp} – {filas[0][0]}")
            continue
        base = " ".join([nombre] + specs)
        # "$ 930 X1" / "$ 920 X 5" / "$ 910 X 10": un solo producto con precios por cantidad
        if len(filas) > 1 and all(p is None for _, p in filas) and all(re.search(r"X\s?\d+\s*$", f) for f, _ in filas):
            filas = [(" / ".join(f.strip() for f, _ in filas), None)]
        for precio_txt, propio in filas:
            m = re.match(r"((?:U\$S?|\$)\s?[\d.,]+(?:\s?X\s?\d+)?(?:\s*/\s*(?:U\$S?|\$)\s?[\d.,]+\s?X\s?\d+)*)\s*(.*)$", precio_txt, re.I)
            precio, cola = (m.group(1), m.group(2)) if m else (precio_txt, "")
            extra = ""
            if propio:
                cols = propio[0]
                extra = propio[1]
            else:
                tecl = " (Español)" if re.search(r"ESPA[ÑN]OL", cola, re.I) else ""
                cola = re.sub(r"\((?:INGL[EÉ]S|ESPA[ÑN]OL)\)", "", cola, flags=re.I).strip()
                cols = cola or " / ".join(re.sub(r"\s*\(Español\)", "", c) for c in colores)
                extra = tecl or (" (Español)" if any("(Español)" in c for c in colores) else "")
            precio = re.sub(r"X\s?1\b", "", precio, flags=re.I)
            precio = re.sub(r"(?:U\$S?|\$)\s?([\d.,]+)\s?X\s?(\d+)", r"USD \1 x\2", precio)
            precio = re.sub(r"^(?:U\$S?|\$)\s?", "USD ", precio.strip()).replace("/", " ")
            linea = f"▪ {base}{extra} – {precio}"
            if cols:
                linea += " | " + cols.replace(" / ", " . ")
            salida.append(linea)
    return "\n".join(salida)


RE_PRECIO_U = re.compile(r"[-–]?\s*u\$\s?(\d{1,3}(?:\.\d{3})+|\d+)", re.I)


def _formato_belgrano(texto: str) -> str | None:
    """Formato Belgrano: títulos entre 🔹 o ‼, "CÓDIGO: PRODUCTO - u$ 785", debajo la ficha
    ("8GB RAM, 256GB") y el color "( Indigo )"; relojes por tamaño ("*44mm . - u$ 280*") con
    una malla por línea; cantidades "* - 5x u$ 145". Se reescribe como renglones con viñeta."""
    if not re.search(r"u\$", texto) or not re.search(r"[🔹🔷‼]", texto):
        return None
    from .colores import leer_colores

    def es_color(t: str) -> bool:
        conocidos, desconocidos = leer_colores(t)
        return bool(conocidos) and not desconocidos

    filas: list[dict] = []
    seccion, talla, precio_talla = "", "", None
    for cruda in html.unescape(texto).replace("”", '"').replace("“", '"').splitlines():
        es_titulo = bool(re.search(r"[🔹🔷‼]", cruda)) or bool(re.match(r"^\s*🔥\s*\*[^*]+\*\s*🔥\s*$", cruda))
        if re.search(r"USDT|GARANT|PARA TODOS", cruda, re.I):
            continue  # condiciones de pago y saludos
        l = re.sub(r"\*?(?:ULT(?:IMAS?)?\.?\s?HORA|ULTIMAS?|OFERT[OÓ]NN*|OFERTA+|\d{1,2}\s?HS)\*?", " ", cruda, flags=re.I)
        l = re.sub(r"\s+", " ", "".join(c for c in l if not _es_emoji(c) and c not in "‼❗*")).strip(" .:")
        if not l or not re.search(r"\w", l):
            continue
        if es_titulo and not RE_PRECIO_U.search(l):
            seccion = re.sub(r"\b(LISTADO|ACCESORIOS)\b|[:!]", " ", l, flags=re.I)
            seccion = re.sub(r"\bSERIE\b", "SERIES", re.sub(r"\s+", " ", seccion)).strip(" .")
            seccion = re.sub(r"^WATCH\b", "APPLE WATCH", seccion, flags=re.I)
            seccion = re.sub(r"\b(\d+)G\b", r"\1GB", seccion)
            talla, precio_talla = "", None
            continue
        m_talla = re.match(r"^(\d{2})\s?mm\b", l, re.I)
        precio = RE_PRECIO_U.search(l)
        if m_talla:
            talla = f"{m_talla.group(1)}MM"
            precio_talla = precio.group(1) if precio else None
            continue
        cant = re.match(r"^[-\s]*(\d+)\s?x\s?u\$\s?(\d+)", l, re.I)
        if cant:
            n, v = int(cant.group(1)), cant.group(2)
            if n == 1 or not filas:
                filas.append({"desc": seccion, "precio": v, "colores": "", "cant": {}})
            else:
                filas[-1]["cant"][n] = v
            continue
        reloj = "WATCH" in seccion.upper()
        if precio:
            antes = l[:precio.start()].strip(" -–.")
            despues = l[precio.end():]
            antes = re.sub(r"^[A-Z0-9]{5}(?:[A-Z]{2}/A)?:\s*", "", antes)  # "MHFF4: MACBOOK NEO..."
            par = re.findall(r"\(([^)]*)\)", despues)
            colores = " / ".join(re.sub(r"\s+-\s+", " / ", x.strip()) for x in par)
            extra = " (Español)" if re.search(r"ESPA[ÑN]OL", despues, re.I) else ""
            limpio = antes.strip("() ")
            if es_color(limpio):
                desc, colores = " ".join(x for x in (seccion, talla) if x), limpio
            elif reloj:
                desc = " ".join(x for x in (seccion, talla, antes) if x)
            elif re.match(r"^\d+\s?[GT]", antes):
                capacidad = re.sub(r"^(\d+)\s?G\b", r"\1GB", antes)
                desc = f"{seccion} {capacidad}"
            elif seccion.upper() == "SAMSUNG" and "SAMSUNG" not in antes.upper():
                desc = f"SAMSUNG {antes}"  # "S25 ULTRA 12 + 256GB" bajo "LISTADO SAMSUNG"
            else:
                desc = antes
            filas.append({"desc": desc + extra, "precio": precio.group(1), "colores": colores, "cant": {}})
            continue
        # Línea sin precio
        par = re.search(r"\(([^)]*)\)", l)
        limpio = par.group(1).strip() if par else l.strip("() ")  # "( Black - Glacier ) Pueden ser mix colors"
        if reloj and precio_talla:
            filas.append({"desc": f"{seccion} {talla} {l}", "precio": precio_talla, "colores": "", "cant": {}})
        elif filas and not filas[-1]["colores"] and (es_color(re.sub(r"\s+-\s+", " / ", limpio))
                                                     or (" - " in limpio and not re.search(r"\d", limpio))):
            filas[-1]["colores"] = re.sub(r"\s+-\s+", " / ", limpio)  # colores, aunque alguno no se conozca
        elif filas and re.search(r"\d+\s?GB|CPU|GPU", l, re.I):
            filas[-1]["desc"] += " " + l  # ficha: "CHIP A18 PRO, 6 CPU, 5 GPU, 8GB RAM, 256GB"
    salida = []
    for f in filas:
        colores = f["colores"]
        if "MACBOOK" in f["desc"].upper():
            colores = re.sub(r"^STAR$", "Starlight", colores.strip(), flags=re.I)  # en Mac, "Star" es Starlight
        precio = f"USD {f['precio']}" + "".join(f" USD {v} x{n}" for n, v in sorted(f["cant"].items()))
        salida.append(f"▪ {f['desc']} – {precio}" + (f" | {colores.replace(' / ', ' . ')}" if colores else ""))
    return "\n".join(salida)


RE_TITULO_CURSIVA = re.compile(r"^[^\w*]+_(.+?)_\W*$")  # "📱 _iPad Air 11” M4 (Wi-Fi)_"
RE_CAPACIDAD_PRECIO = re.compile(r"^🔹\s*(\d+)\s?(GB|TB)(?:\s?GB)?\s*[-–]\s*US\$\s?([\d.]+)\s*$", re.I)
RE_COLOR_CODIGO = re.compile(r"^[•\-–]\s*([^\d($]*?)\s*\(?([A-Z0-9]{4,6}LL/A)\)?\s*(?:[-–]?\s*US\$\s?([\d.]+))?\s*$", re.I)


def _formato_titulo_cursiva(texto: str) -> str:
    """Formato Coral (23/12): modelo en cursiva, "🔹 128 GB - US$785" y debajo un renglón por color con su código.

    Reescribe solo esos bloques como "▪ producto – precio | colores". Un color con precio propio va aparte.
    Si un código de Apple aparece en dos productos distintos, esos colores quedan pendientes (regla del 21/12)."""
    lineas = [l.replace("\u2060", "").strip() for l in texto.splitlines()]
    if not any(RE_CAPACIDAD_PRECIO.match(l) for l in lineas):
        return texto
    salida: list = []
    titulo, fila = "", None
    productos_por_codigo: dict[str, set[str]] = {}
    for cruda, l in zip(texto.splitlines(), lineas):
        t, cap = RE_TITULO_CURSIVA.match(l), RE_CAPACIDAD_PRECIO.match(l)
        color = RE_COLOR_CODIGO.match(l) if fila else None
        if t:
            titulo, fila = t.group(1), None
        elif cap and titulo:
            fila = {"desc": f"{titulo} {cap.group(1)}{cap.group(2).upper()}", "precio": cap.group(3), "colores": []}
            salida.append(fila)
            continue
        elif color:
            codigo = color.group(2).upper()
            fila["colores"].append((color.group(1).strip(), codigo, color.group(3) or fila["precio"]))
            productos_por_codigo.setdefault(codigo, set()).add(fila["desc"])
            continue
        elif titulo and (not l or set(l) <= set("-–—_ ")):
            pass  # una línea en blanco o un separador no corta el bloque
        else:
            titulo, fila = "", None
        salida.append(cruda)
    final = []
    for f in salida:
        if isinstance(f, str):
            final.append(f)
            continue
        if not f["colores"]:
            final.append(f"▪ {f['desc']} – USD {f['precio']}")
        grupos: dict[tuple[str, str], list[str]] = {}
        for nombre, codigo, precio in f["colores"]:
            repetido = f" CODIGO REPETIDO {codigo[:-4]}" if len(productos_por_codigo[codigo]) > 1 else ""
            grupos.setdefault((repetido, precio), []).append(nombre)
        for (repetido, precio), nombres in grupos.items():
            colores = " . ".join(n for n in nombres if n)
            final.append(f"▪ {f['desc']}{repetido} – USD {precio}" + (f" | {colores}" if colores else ""))
    return "\n".join(final)


def leer_lista(texto: str) -> tuple[list[Renglon], list[str]]:
    """Devuelve (renglones con precio, líneas con producto que no se pudieron leer)."""
    # Varios mensajes pegados en una línea (formato Kondor): "... — Blue.  ```⌚ APPLE WATCH"
    texto = re.sub(r"```[.\s]*```\s*(?=[^\w\s*`])", "\n", texto)
    texto = re.sub(r"\.\s+```(?=[^\w\s*`])", "\n", texto)
    texto = _formato_titulo_cursiva(texto)
    texto = _formato_belgrano(texto) or _formato_bloques(texto) or texto
    salida: list[Renglon] = []
    sin_leer: list[str] = []
    seccion = ""
    colores_modelo = ""
    modelo = ""  # formato Kondor: el modelo va como subtítulo
    subtitulo_emoji = False  # formato IP Ricky: "📱 iPhone 18 Pro" y debajo un renglón por variante
    item: _Item | None = None
    for cruda in texto.splitlines():
        linea = limpiar_linea(cruda)
        if not linea or not re.search(r"[0-9A-Za-zÀ-ÿ]", linea):
            continue  # separadores como "__________" o "▔▔▔"
        if linea.startswith(SECCION):
            _cerrar(item, salida, sin_leer)
            item, modelo, subtitulo_emoji, colores_modelo = None, "", False, ""
            seccion = linea[len(SECCION):].strip()
            continue
        if linea.startswith("~~"):
            _cerrar(item, salida, sin_leer)
            item = None
            texto_modelo = "".join(c for c in linea[2:] if not _es_emoji(c)).strip()
            texto_modelo = re.sub(r"^ACCESORIOS\s+", "", texto_modelo, flags=re.I)  # "Accesorios PS5" + "Joystick"
            modelo = texto_modelo if len(texto_modelo) <= 60 else ""
            subtitulo_emoji = bool(modelo)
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
        por_x = RE_DESDE_X.match(plano) if subtitulo_emoji else None
        if por_x:
            # "X10 – USD 17" debajo de "🔌 Cargador 20W Original": se vende desde esa cantidad.
            n, v = int(por_x.group(1)), float(por_x.group(2).replace(",", "."))
            v = int(v) if v == int(v) else v
            previo = salida[-1] if salida else None
            if previo is not None and previo.descripcion == modelo:
                previo.por_cantidad[n] = v
                previo.original += "\n" + cruda.strip()
            else:
                atributos = [f"MINIMO {n} UNIDADES"] if n > 1 else []
                salida.append(Renglon(seccion, modelo, atributos, v, "", {}, cruda.strip()))
            continue
        if modelo and item is None and _precio(plano) and (len(plano) < 20 or subtitulo_emoji):
            item = _Item(seccion, f"{modelo} {plano}", cruda.strip())
            if colores_modelo:
                item.lineas.append(colores_modelo)
            _cerrar(item, salida, sin_leer)
            item = None
            continue
        if item is None and not modelo and _precio(plano):
            antes_precio = re.split(r"US\$|U\$S?|USD|\$", plano, maxsplit=1, flags=re.I)[0]
            from .colores import leer_colores
            conocidos, desconocidos = leer_colores(re.sub(r"[()\-]", " ", antes_precio))
            solo_color = bool(conocidos) and not desconocidos and not re.search(r"\d", antes_precio)  # "( Purple ) - u$ 515" debajo del título
            if re.search(r"[A-Za-z]{2}", antes_precio) and not (solo_color and seccion):
                item = _Item(seccion, plano, cruda.strip())  # "IPHONE 17 256 NEW *USD 945*" sin viñeta
                continue
            if seccion:
                item = _Item(seccion, seccion, cruda.strip())  # formato Coral: el título es el producto
                item.lineas.append(linea)
                continue
        if item is None or (modelo and not _precio(plano)):
            # Subtítulo de modelo (formato Kondor) o texto suelto.
            if not _precio(plano) and len(plano) <= 40 and re.search(r"[A-Za-z]", plano):
                _cerrar(item, salida, sin_leer)
                item = None
                from .colores import leer_colores
                conocidos, desconocidos = leer_colores(plano)
                if modelo and conocidos and not desconocidos:
                    colores_modelo = plano  # "PS5 JOYSTICK" y abajo "Blue/Red/White": son sus colores
                    continue
                modelo, colores_modelo = plano, ""
                # "*SE 3*" en negrita y debajo "40mm · *U$ 275* — Midnight": un renglón por variante
                subtitulo_emoji = linea.startswith(NEGRITA)
            continue
        otra_capacidad = (RE_ALMACENAMIENTO_INICIO.match(plano) and RE_ALMACENAMIENTO_INICIO.match(item.cabeza)
                          and _precio(item.cabeza))  # "256GB ... *1430*" y abajo "512GB ... *1650*"
        if _precio(plano) and (otra_capacidad or _es_producto_nuevo(plano)):
            # Renglón sin viñeta con su propio producto y precio (formato Di Electronics)
            _cerrar(item, salida, sin_leer)
            item = _Item(seccion, plano, cruda.strip())
            continue
        item.lineas.append(linea)
        item.original.append(cruda.strip())
    _cerrar(item, salida, sin_leer)
    salida = _unir_precios_por_cantidad(salida)
    for r in salida:
        # Formato Coral: "128GB | Desert • Black — US$750": lo que va después de "|" son los colores
        if not r.colores.strip() and " | " in r.descripcion:
            r.descripcion, r.colores = [x.strip() for x in r.descripcion.split(" | ", 1)]
    if re.search(r"\bA PEDIDO\b", unicodedata.normalize("NFKC", texto).upper()):
        for r in salida:
            r.atributos.append("A PEDIDO")
    return salida, sin_leer


_RE_POR_X = re.compile(r"^\W*(?:US|U)?\$\s?\d+(?:[.,]\d+)?\s*X\s?(\d+)\b", re.I)  # "$75 X1", "US$73 X3"


def _unir_precios_por_cantidad(renglones: list[Renglon]) -> list[Renglon]:
    """Coral: "$75 X1", "$73 X3", "$72 X5" debajo del producto. X1 es el precio por unidad;
    los demás son precios por cantidad (antes se tomaba el último como si fuera por unidad)."""
    salida: list[Renglon] = []
    con_x: set[int] = set()  # renglones que vinieron con "Xn"
    for r in renglones:
        m = _RE_POR_X.search(r.original.splitlines()[-1]) if r.original else None
        previo = salida[-1] if salida else None
        if (m and previo is not None and id(previo) in con_x and previo.descripcion == r.descripcion
                and previo.seccion == r.seccion and previo.colores == r.colores):
            n = int(m.group(1))
            if n > 1:
                previo.por_cantidad[n] = r.precio
            else:
                previo.precio = r.precio
                previo.atributos = [a for a in previo.atributos if not a.startswith("MINIMO ")]
            previo.original += "\n" + r.original
            continue
        if m:
            if int(m.group(1)) > 1:
                r.atributos.append(f"MINIMO {int(m.group(1))} UNIDADES")
            con_x.add(id(r))
        salida.append(r)
    return salida


def es_lista_parcial(texto: str, renglones: list[Renglon]) -> bool:
    """Un adelanto de ofertas ('listas completas abajo') no reemplaza la lista entera."""
    t = unicodedata.normalize("NFKC", texto).upper()
    pistas = ("COMPLETAS ABAJO", "COMPLETA ABAJO", "LISTA COMPLETA MAS TARDE", "LISTA COMPLETA MÁS TARDE")
    return any(p in t for p in pistas)
