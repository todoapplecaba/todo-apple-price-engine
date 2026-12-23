"""Normalización: de la descripción de cada proveedor a un producto único.

Reglas del documento "Proceso actual de listas de precios", sección 2:
dos renglones son el mismo producto solo si coinciden todos los atributos que
cambian el precio. Si falta un dato que cambia el producto y no hay regla por
defecto, el renglón queda pendiente: no se adivina.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .lectura import Renglon

# Categorías en el orden fijo de las listas de venta (sección 6).
CATEGORIAS = [
    ("iphone", "📱", "IPHONE NUEVOS", "iPhone", True),
    ("iphone_cpo", "📱", "IPHONE CPO Y TESTER", "iPhone CPO y tester", False),
    ("macbook", "💻", "MACBOOK", "MacBook", True),
    ("mac", "🖥️", "MAC DE ESCRITORIO Y PANTALLAS", "Mac y pantallas", False),
    ("ipad", "📲", "IPAD", "iPad", True),
    ("watch", "⌚", "APPLE WATCH", "Apple Watch", False),
    ("airpods", "🎧", "AIRPODS", "AirPods", False),
    ("accesorios_apple", "🔌", "ACCESORIOS APPLE", "Accesorios Apple", False),
    ("samsung", "📱", "SAMSUNG", "Samsung", False),
    ("motorola", "📱", "MOTOROLA", "Motorola", False),
    ("xiaomi", "📱", "XIAOMI", "Xiaomi", False),
    ("otras_marcas", "📱", "INFINIX, REALME, OUKITEL Y HOTWAV", "Otras marcas", False),
    ("tablets", "📲", "TABLETS", "Tablets", False),
    ("consolas", "🎮", "CONSOLAS", "Consolas", False),
    ("meta", "🕶️", "META, RAY-BAN Y OAKLEY", "Meta y Oakley", False),
    ("audio", "🔊", "AUDIO", "Audio", False),
    ("otros_accesorios", "🔌", "OTROS ACCESORIOS", "Otros accesorios", False),
]
NOTAS_CATEGORIA = {
    "iphone": "Todos eSIM, salvo que se aclare",
    "macbook": "Teclado en inglés, salvo que se aclare",
}
ORDEN_IPHONE = ["Duo", "18 Pro Max", "18 Pro", "18", "17 Pro Max", "17 Pro", "17", "17E", "16 Pro Max",
                "16 Pro", "16 Plus", "16", "16E", "15 Pro Max", "15 Pro", "15"]

# Marcas que se ignoran sin preguntar (reglas confirmadas por Fiamma y Juan).
MARCAS_IGNORADAS = {"LOC", "ULTIMO", "ÚLTIMO", "ORIGINAL", "EN CAJA", "USA"}


@dataclass
class Producto:
    categoria: str
    grupo: str          # subtítulo en negrita (iPhone, MacBook, iPad) o nombre completo
    variante: str       # "256GB", "16/512GB (teclado español)"; vacío si no corresponde
    tipo: str = "equipo"  # equipo, cargador, cable, pencil, airtag, magic_mouse, magic_keyboard, joystick
    avisos: list[str] = field(default_factory=list)
    # Para completar la RAM de Samsung cuando falta (regla del 22/12)
    clave_extra: str = ""  # dato que separa productos pero no se muestra (RAM de Samsung S)
    familia: str = ""
    almacenamiento: str = ""
    ram: str | None = None
    color: str = ""  # cuando el color sale de la descripción (color de caja del Apple Watch)

    @property
    def clave(self) -> str:
        if self.clave_extra.startswith("COD:"):
            return f"{self.categoria}|{self.clave_extra}".upper()  # mismo código de Apple = mismo producto
        return f"{self.categoria}|{self.grupo}|{self.variante}|{self.clave_extra}".upper()

    @property
    def nombre(self) -> str:
        return f"{self.grupo} {self.variante}".strip()


@dataclass
class Resultado:
    producto: Producto | None = None
    ignorado: str | None = None     # motivo por el que no se carga (usados, open box)
    pendiente: str | None = None    # motivo por el que necesita revisión


def _sin_tildes(texto: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def _t(r: Renglon) -> str:
    t = _sin_tildes(" ".join([r.descripcion] + r.atributos).upper())
    s = _sin_tildes(r.seccion.upper())
    # Formato Coral: el modelo está en el título ("IPHONE 18 PRO") y el renglón dice solo "256GB"
    if "IPHONE" in s and "IPHONE" not in t and re.match(r"^\s*\d+\s?(GB|TB)\b", t):
        t = s + " " + t
    if "APPLE WATCH" in s and "WATCH" not in t:
        t = "APPLE WATCH " + t  # Kondor: "SE 3 40mm" bajo "APPLE WATCH"
    if "SAMSUNG" in s and "SAMSUNG" not in t and t.strip().startswith("GALAXY"):
        t = "SAMSUNG " + t
    # Coral: título corto ("16 PRO", "S25 ULTRA") y el renglón dice solo "128GB" o "12-512GB"
    if re.match(r"^\s*\d+(\s?(GB|TB)|-\d+\s?(GB|TB))\b", t):
        if re.fullmatch(r"(1[1-9]|2\d)\s?(E|PRO|PRO MAX|PLUS|AIR|MINI)?", s.strip()):
            t = f"IPHONE {s.strip()} {t}"
        elif re.fullmatch(r"(GALAXY\s)?(S|A|M)\d{2}(\s?(ULTRA|FE|PLUS|EDGE|\+))?|Z\s?(FOLD|FLIP)\s?\d", s.strip()):
            t = f"SAMSUNG {s.strip()} {t}"
    return t


def _almacenamiento(texto: str) -> str | None:
    m = re.search(r"\b(\d+)\s?(GB|TB)\b", texto)
    if m:
        return f"{m.group(1)}{m.group(2)}"
    m = re.search(r"\b(64|128|256|512)\b", texto)
    if m:
        return f"{m.group(1)}GB"
    return None


def _ram_alm(texto: str) -> tuple[str | None, str | None]:
    m = re.search(r"\b(\d{1,2})\s?(?:GB)?\s?[/-]\s?(\d+)\s?(GB|TB)?\b", texto)  # "12/512GB", "12-512GB"
    if m:
        unidad = m.group(3) or ("TB" if m.group(2) in ("1", "2") else "GB")
        return m.group(1), f"{m.group(2)}{unidad}"
    m = re.search(r"\b(\d{1,2})\s?GB\s?RAM\b.*?\b(\d+)\s?(GB|TB)\b", texto)  # "16GB RAM, 1TB"
    if m:
        return m.group(1), f"{m.group(2)}{m.group(3)}"
    m = re.search(r"\b(4|6|8|12|16|18|24|32|36|48|64|96|128)\s?(?:GB)?\s*(?:[+·]\s*)?(\d+)\s?(GB|TB)\b", texto)  # "16GB 512GB", "12 + 512GB"
    if m:
        return m.group(1), f"{m.group(2)}{m.group(3)}"
    return None, _almacenamiento(texto)


def _titulo(texto: str) -> str:
    especiales = {"JBL": "JBL", "PS5": "PS5", "GTA": "GTA", "VI": "VI", "LTE": "LTE", "WIFI": "Wi-Fi",
                  "NFC": "NFC", "USB": "USB", "USB-C": "USB-C", "GT": "GT", "SE": "SE", "FE": "FE",
                  "OLED": "OLED", "GPS": "GPS", "S/M": "S/M", "M/L": "M/L", "CELL": "Cellular", "5G": "5G", "4G": "4G", "XBOX": "Xbox", "POCO": "Poco", "MAH": "mAh"}
    salida = []
    for w in texto.split():
        u = w.upper()
        if u in especiales:
            salida.append(especiales[u])
        elif re.search(r"\d", w):
            salida.append(re.sub(r"MAH$", "mAh", u))
        else:
            salida.append(w.capitalize())
    texto = " ".join(salida)
    texto = re.sub(r"(\d+)MM\b", r"\1 mm", texto)
    return re.sub(r"\(([^)]*)\)", lambda m: "(" + (m.group(1).lower() if not re.search(r"\d", m.group(1)) else m.group(1)) + ")", texto)


def _sin_marcas(texto: str) -> str:
    t = texto
    for m in sorted(MARCAS_IGNORADAS, key=len, reverse=True):
        t = re.sub(rf"\b{re.escape(m)}\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# ---------------------------------------------------------------- iPhone
def _iphone(r: Renglon, t: str, estado: str) -> Resultado:
    m = re.search(r"(?:IPHONE\s*)?\b(DUO|\d{2}\s?E|\d{2})\b\s*(PRO\s?MAX|PRO|PLUS|AIR)?", t)
    if not m:
        return Resultado(pendiente="no se reconoce el modelo de iPhone")
    modelo = m.group(1).replace(" ", "")
    modelo = "Duo" if modelo == "DUO" else modelo
    if m.group(2):
        modelo += " " + {"PROMAX": "Pro Max", "PRO MAX": "Pro Max", "PRO": "Pro", "PLUS": "Plus", "AIR": "Air"}[m.group(2)]
    resto = t[m.end():]
    alm = _almacenamiento(resto)
    if not alm:
        return Resultado(pendiente="falta la capacidad del iPhone")
    avisos = []
    if re.search(r"SIM\s?/\s?E-?SIM|E-?SIM\s?/\s?SIM", t):
        sim = " (SIM + eSIM)"
    elif re.search(r"E-?SIM", t) and re.search(r"SIM-?F", t):
        sim = ""
        avisos.append("dice eSIM y SIM física a la vez: se tomó como eSIM (regla actual, a confirmar)")
    elif re.search(r"\bSIM\b", t.replace("E-SIM", "").replace("ESIM", "")) and "DUAL" not in t:
        sim = " (SIM física)"
    else:
        sim = ""
    if estado == "nuevo":
        return Resultado(Producto("iphone", f"iPhone {modelo}", f"{alm}{sim}", avisos=avisos))
    etiqueta = " (CPO)" if estado == "cpo" else " (tester grado A)"
    return Resultado(Producto("iphone_cpo", f"iPhone {modelo} {alm}{sim}{etiqueta}", "", avisos=avisos))


# ---------------------------------------------------------------- Samsung
def _samsung(r: Renglon, t: str) -> Resultado:
    tt = re.sub(r"\b(SAMSUNG|5G|4G|DUAL[\s-]?SIM)\b", " ", t)
    m = re.search(r"\b(Z\s?FOLD\s?\d|Z\s?FLIP\s?\d|S\d{2}\s?FE|S\d{2}\s?ULTRA|S\d{2}\s?PLUS|S\d{2}\+?|A\d{2}S?)\b", tt)
    if not m:
        return Resultado(pendiente="no se reconoce el modelo de Samsung")
    familia = re.sub(r"\s+", " ", re.sub(r"(S\d{2})(FE|ULTRA|PLUS)", r"\1 \2", m.group(1))).title().replace("Fe", "FE")
    ram, alm = _ram_alm(tt[m.end():])
    if not alm:
        return Resultado(pendiente="falta la capacidad")
    extra = " (con cargador)" if re.search(r"CON CARGADOR|C/CARG", t) else ""
    extra += " (sin cargador)" if re.search(r"S/CARG|SIN CARGADOR", t) else ""
    p = Producto("samsung", "", "", familia=f"Samsung {familia}", almacenamiento=alm, ram=ram)
    p.grupo, p.variante = _samsung_nombre(p, extra)
    p.clave_extra = p.ram or ""
    return Resultado(p)


def _samsung_nombre(p: Producto, extra: str = "") -> tuple[str, str]:
    # En la lista de Juan los S y S Ultra se muestran solo con capacidad; A y FE con RAM.
    familia = p.familia
    muestra_ram = " FE" in familia or familia.startswith("Samsung A")
    if p.ram is None or not muestra_ram:
        cap = p.almacenamiento
    else:
        cap = f"{p.ram}/{p.almacenamiento}"
    return f"{familia} {cap}{extra}", ""


def completar_ram(productos: list[Producto]) -> list[tuple[Producto, str | None]]:
    """Regla del 22/12: si modelo + capacidad existe con una sola RAM, se completa sola."""
    opciones: dict[tuple[str, str], set[str]] = {}
    for p in productos:
        if p.categoria == "samsung" and p.ram:
            opciones.setdefault((p.familia, p.almacenamiento), set()).add(p.ram)
    salida = []
    for p in productos:
        if p.categoria == "samsung" and p.ram is None:
            rams = opciones.get((p.familia, p.almacenamiento), set())
            if len(rams) == 1:
                extra = p.grupo[len(f"{p.familia} {p.almacenamiento}"):]
                p.ram = next(iter(rams))
                p.grupo, p.variante = _samsung_nombre(p, extra)
                p.clave_extra = p.ram
                p.avisos.append(f"no decía la RAM: se completó {p.ram}GB (única opción conocida)")
                salida.append((p, None))
            elif rams:
                salida.append((p, f"falta la RAM y hay varias opciones ({', '.join(sorted(rams))})"))
            else:
                salida.append((p, "falta la RAM y no hay otra lista para compararla"))
        else:
            salida.append((p, None))
    return salida


# ---------------------------------------------------------------- Mac
def _mac(r: Renglon, t: str) -> Resultado:
    tt = t + " " + r.seccion.upper()
    chip = re.search(r"\bM(\d)(?:\s?(PRO|MAX))?\b", tt)
    tam = re.search(r"\b(13|14|15|16)(?:[.,]\d)?\s?(?:\"|''|”|PULG)", tt)
    if not tam:
        tam = re.search(r"\b(13|14|15|16)(?:[.,]\d)?\b(?!\s?/)", tt.replace("MAC M", "MAC "))
    if "IMAC" in tt or "STUDIO DISPLAY" in tt:
        return Resultado(pendiente="iMac o monitor: falta definir el formato")
    if re.search(r"\bMAC\s?(MINI|STUDIO)\b", tt):
        # Formato de Juan (22/12): "Mac Mini M6 16/512GB", "Mac Studio M5 Max 36/512GB"
        ram, alm = _ram_alm(re.sub(r"\b\d{1,2}\s?C(?:ORE)?\s?(CPU|GPU)\b|\b\d{1,2}\s?(CPU|GPU)\b", " ", tt))
        if not chip or not ram or not alm:
            return Resultado(pendiente="falta el chip, la RAM o el disco de la Mac")
        tipo = "Mini" if re.search(r"\bMAC\s?MINI\b", tt) else "Studio"
        chip_txt = f"M{chip.group(1)}" + (f" {chip.group(2).title()}" if chip.group(2) else "")
        return Resultado(Producto("macbook", f"Mac {tipo} {chip_txt}", f"{ram}/{alm}"))
    ram, alm = _ram_alm(re.sub(r"\b1[3-6][.,]\d\b", " ", tt))
    if "NEO" in tt:
        modelo = "Neo"
        chip_txt = ""
    elif not tam or not chip:
        return Resultado(pendiente="falta el tamaño o el chip de la MacBook")
    elif "AIR" in tt or tam.group(1) in ("13", "15"):
        modelo = "Air"
        chip_txt = f" M{chip.group(1)}" + (f" {chip.group(2).title()}" if chip.group(2) else "")
    elif tam.group(1) in ("14", "16"):
        modelo = "Pro"
        chip_txt = f" M{chip.group(1)}" + (f" {chip.group(2).title()}" if chip.group(2) else "")
    else:
        return Resultado(pendiente="no se reconoce el modelo de MacBook")
    if not tam:
        return Resultado(pendiente="falta el tamaño de la MacBook")
    if modelo == "Neo" and alm and not ram:
        ram = "8"  # toda MacBook Neo es de 8GB, aunque el proveedor no lo diga (Fiamma, 22/12)
    if not ram or not alm:
        return Resultado(pendiente="falta la RAM o el disco de la MacBook")
    teclado = " (teclado español)" if re.search(r"ESPA[ÑN]OL|\bESP\b", tt) else ""
    variante = f"{ram}/{alm}" if alm.endswith("GB") else f"{ram}GB/{alm}"
    return Resultado(Producto("macbook", f'MacBook {modelo}{chip_txt} {tam.group(1)}"', variante + teclado))


# ---------------------------------------------------------------- iPad
def _ipad(r: Renglon, t: str) -> Resultado:
    alm = _almacenamiento(t)
    tam = re.search(r"\b(11|13|10[.,]9|8[.,]3)\s?(?:\"|'')", t)
    chip = re.search(r"\b(M\d|A\d{2}(?:\s?PRO)?)\b", t)
    gen = re.search(r"\((\d)(?:TH|TA|RD|ND)\s?GEN\)|\b(\d)(?:TH|TA)\s?GEN", t)
    if not alm:
        return Resultado(pendiente="falta la capacidad del iPad")
    if "MINI" in t:
        if not chip:
            return Resultado(pendiente="falta el chip del iPad Mini")
        grupo = f"iPad Mini {chip.group(1).replace(' PRO', ' Pro')}"
    elif "AIR" in t:
        if not chip or not tam:
            return Resultado(pendiente="falta el chip o el tamaño del iPad Air")
        grupo = f'iPad Air {chip.group(1)} {tam.group(1)}"'
    elif "PRO" in t:
        if tam and chip and chip.group(1).startswith("M"):
            grupo = f'iPad Pro {chip.group(1)} {tam.group(1)}"'
        elif tam and gen:
            grupo = f'iPad Pro {tam.group(1)}" {gen.group(1) or gen.group(2)}ta gen'
        else:
            return Resultado(pendiente="falta el chip o la generación del iPad Pro")
    else:
        if not chip:
            return Resultado(pendiente="falta el chip del iPad")
        grupo = f"iPad {chip.group(1)}"
    cel = " + Cellular" if re.search(r"CELL|LTE|\b5G\b", t) else ""
    return Resultado(Producto("ipad", grupo, f"{alm}{cel}"))


# ---------------------------------------------------------------- AirPods y accesorios Apple
def _airpods(r: Renglon, t: str) -> Resultado:
    if "MAX" in t:
        nombre = "AirPods Max"
    elif re.search(r"PRO\s?3|PRO 3ERA|PRO 3 GEN", t):
        nombre = "AirPods Pro 3"
    elif re.search(r"PRO\s?2", t):
        nombre = "AirPods Pro 2"
    elif re.search(r"AIRPODS\s?4", t):
        anc = re.search(r"CANCELACI|\bANC\b|NOISE", t)
        nombre = "AirPods 4 con cancelación de ruido" if anc else "AirPods 4"
    else:
        m = re.search(r"AIRPODS\s?(\d)", t)
        if not m:
            return Resultado(pendiente="no se reconoce el modelo de AirPods")
        nombre = f"AirPods {m.group(1)}"
        if "WIRELESS" in t or re.search(r"CARGA\s?IN(AL|\.|\b)", t):
            nombre += " (estuche inalámbrico)"
    return Resultado(Producto("airpods", nombre, ""))


def _cable(r: Renglon, t: str, apple: bool) -> Resultado:
    tt = t.replace("USBC", "USB-C").replace("TIPO C", "USB-C")
    tt = re.sub(r"USB\s?-?\s?C\b", "USB-C", tt)
    tt = re.sub(r"USB-C\s?/\s?USB-C", "USB-C A USB-C", tt)  # "(USB-C /USB -C)"
    largo = re.search(r"\b(\d(?:[.,]\d)?)\s?M(?:TS?|ETROS?)?\b", tt)
    if not largo:
        return Resultado(pendiente="el cable no aclara el largo (si no lo especifica, no se carga)")
    if re.search(r"\bC\s?A\s?L\b|LIGHTNING", tt):
        ext = "USB-C a Lightning"
    elif re.search(r"USB-C\s?A\s?USB-C|MALLADO|C\s?A\s?C\b", tt):
        ext = "USB-C a USB-C"
    else:
        return Resultado(pendiente="no se reconoce el tipo de cable")
    marca = "Apple" if apple else _titulo(t.split()[1] if len(t.split()) > 1 else "")
    cat = "accesorios_apple" if apple else "otros_accesorios"
    return Resultado(Producto(cat, f"Cable {marca} {ext} {largo.group(1).replace('.', ',')} m", "", tipo="cable"))


def _es_equipo(t: str) -> bool:
    return bool(re.search(r"SAMSUNG [AS]\d|IPHONE|MOTOROLA|XIAOMI (REDMI|POCO)|\d+/\d+", t))


def _cargador(r: Renglon, t: str, seccion: str) -> Resultado:
    w = re.search(r"\b(\d{2,3})\s?W\b", t)
    if "PORTATIL" in t or "PORTÁTIL" in t or "MAH" in t:
        return Resultado(Producto("otros_accesorios", _titulo(_sin_marcas(t)), "", tipo="cargador"))
    if "SAMSUNG" in t:
        return Resultado(Producto("otros_accesorios", _titulo(_sin_marcas(t)), "", tipo="cargador"))
    if not w:
        return Resultado(pendiente="el cargador no aclara la potencia")
    apple = "APPLE" in t or not re.search(r"XIAOMI|SAMSUNG|MOTOROLA", t)
    if not apple:
        return Resultado(Producto("otros_accesorios", _titulo(_sin_marcas(t)), "", tipo="cargador"))
    aviso = [] if "APPLE" in t else ["cargador sin marca en el renglón: se tomó como Apple por la sección"]
    return Resultado(Producto("accesorios_apple", f"Cargador Apple {w.group(1)}W", "", tipo="cargador", avisos=aviso))


RE_MALLA = re.compile(
    r"\b((?:(?:NAVY BLUE|LIGHT BLUSH|BLACK|SAND|OLIVE|BLUE|PINK|WHITE|PURPLE|GREEN|STARLIGHT|MIDNIGHT|GREY|GRAY|"
    r"CHARCOAL|DENIM|ORANGE|RED|INDIGO|TAN|TITANIUM)\s+){1,2})?(?:TRANSLUCENT\s+|TRANSL\s+)?"
    r"(?:SPORT\s+BAND|SPORT\s+LOOP|OCEAN\s+BAND|TRAIL\s+LOOP|ALPINE\s+LOOP|MILANESE\s+LOOP|S/BAND|S/B|BAND|LOOP)\b")
COLORES_CAJA = ["JET BLACK", "SPACE GRAY", "SPACE GREY", "SPACE BLACK", "DARK BRONZE", "LIGHT GOLD", "ROSE GOLD",
                "MIDNIGHT", "STARLIGHT", "SILVER", "NATURAL", "SLATE", "GOLD", "PINK", "BLACK", "WHITE"]


def _watch(r: Renglon, t: str) -> Resultado:
    """Apple Watch: se agrupa por modelo, tamaño y color de caja, sin la malla (como la lista de Juan).
    GPS + Cellular va aparte porque cuesta distinto."""
    tt = re.sub(r"\([^)]*\)", " ", t.upper())
    tt = re.sub(r"\b[A-Z0-9]{5}(?:LL|LW|LS|LZ|AM|CH|LE|ZP|LA)?/A\b", " ", tt)
    tt = re.sub(r"\bSE\s?(\d)\s?(?:DA|ND|RA|RD|TH|TA)?\s?GEN\b", r"SE \1", tt)  # "SE 2da Gen", "SE 3 GEN"
    m = (re.search(r"\bULTRA\s?(\d)\b", tt) or re.search(r"\bSE\s?(\d)\b", tt)
         or re.search(r"\b(?:SERIES|SERIE|S)\s?(\d{1,2})\b", tt) or re.search(r"\bWATCH\s+(\d{1,2})\b", tt))
    tam = re.search(r"\b(\d{2})\s?MM\b", tt)
    if not m or not tam:
        return Resultado(pendiente="Apple Watch: no se reconoce el modelo o el tamaño")
    if "ULTRA" in m.group(0):
        modelo = f"Ultra {m.group(1)}"
    elif m.re.pattern.startswith("\\bSE"):
        modelo = f"SE {m.group(1)}"
    else:
        modelo = f"Series {m.group(1)}"
    cell = " GPS + Cellular" if re.search(r"CELL", tt) and not modelo.startswith("Ultra") else ""
    variante = f"{tam.group(1)}mm{cell}"
    color = ""
    colores_txt = r.colores.upper()
    if colores_txt.strip() and RE_MALLA.search(colores_txt):
        # Ricky: "Titanium Milanese Loop" en el lugar del color: es la malla
        tt += " " + colores_txt
        colores_txt = ""
    if not colores_txt.strip():
        # El color de caja viene en la descripción: se saca la malla ("Navy Blue Sport Band") y queda la caja
        malla = RE_MALLA.search(tt)
        sin_malla = RE_MALLA.sub(" ", tt)
        caja = (next((c for c in COLORES_CAJA if " " in c and re.search(rf"\b{c}\b", tt)), None)  # "JET BLACK"
                or next((c for c in COLORES_CAJA if re.search(rf"\b{c}\b", sin_malla)), None))
        if not caja and malla and malla.group(1) and not re.search(r"\bCASE\b", sin_malla):
            # "MIDNIGHT SPORT BAND": caja y malla del mismo color; "BLACK LIGHT BLUSH SPORT BAND": caja Black
            primera = malla.group(1).split()[0]
            caja = primera if primera in COLORES_CAJA else None
        color = caja.title().replace("Grey", "Gray") if caja else "Todos"
    return Resultado(Producto("watch", f"Apple Watch {modelo}", variante, color=color))


def _consola(r: Renglon, t: str) -> Resultado | None:
    """Mismos nombres que la lista de Juan, para que se comparen los mismos productos entre proveedores."""
    tt = re.sub(r"\(CFI-\d+\)|\bSLIM\b|\bCORE\b|\bSONY\b|PLAYSTATION\s?5?", lambda m: " PS5 " if "PLAYSTATION" in m.group(0) else " ", t)
    tt = re.sub(r"\s+", " ", re.sub(r"\bPS5(\s+PS5)+\b", "PS5", tt)).strip()
    colores = r.colores.upper()
    if "JOYSTICK" in tt or "DUALSENSE" in tt:
        if "GTA" in tt or "GTA" in colores:
            color = "White" if "WHITE" in tt + colores else "Todos"
            return Resultado(Producto("consolas", "Joystick DualSense PS5 GTA VI Limited Edition", "", tipo="joystick",
                                      color=color))
        return Resultado(Producto("consolas", "Joystick DualSense PS5", "", tipo="joystick"))
    if "PS5" not in tt or re.search(r"CHARGING|VOLANTE|JUEGO GTA|GTA VI|WOLVERINE", tt):
        return None
    if "PRO" in tt and re.search(r"\b2\s?TB\b", tt):
        return Resultado(Producto("consolas", "Sony PS5 Pro 2TB", ""))
    if re.search(r"F[IÍ]SICA", tt) and re.search(r"\b1\s?TB\b", tt):
        return Resultado(Producto("consolas", "Sony PS5 Física 1TB", ""))
    if "DIGITAL" in tt and "825" in tt:
        if re.search(r"ASTRO|GRAN TURISMO|CON JUEGO", tt):
            return Resultado(Producto("consolas", "Sony PS5 Digital 825GB + juego (Gran Turismo 7 / Astro Bot)", ""))
        return Resultado(Producto("consolas", "Sony PS5 Digital 825GB", ""))
    return None


def _categoria_generica(t: str, seccion: str) -> str | None:
    s = seccion.upper()
    if "TABLET" in t or "PAD" in t and "IPAD" not in t:
        return "tablets"
    if re.search(r"BUDS|HEADPHONES|AURICULAR|\bJBL\b|PARLANTE|SOUNDBAR|ECHO|BOSE|SONY WH", t) or "AURICULARES" in s:
        return "audio"
    if re.search(r"PS5|PLAYSTATION|JOYSTICK|NINTENDO|XBOX|\bJUEGO\b|VOLANTE", t):
        return "consolas"
    if re.search(r"\bMETA\b|RAY-?BAN|OAKLEY|QUEST", t):
        return "meta"
    if "MOTOROLA" in t:
        return "motorola"
    if re.search(r"XIAOMI|REDMI|\bPOCO\b", t) or re.search(r"XIAOMI|REDMI", s) and re.search(r"\bNOTE\b", t):
        return "xiaomi"
    if re.search(r"INFINIX|REALME|OUKITEL|HOTWAV|TECNO|ZTE|NOKIA", t):
        return "otras_marcas"
    if re.search(r"CARGADOR|CABLE|FUNDA|SOPORTE", t):
        return "otros_accesorios"
    return None


# Usados, seminuevos y open box no entran (Fiamma, 22/12)
RE_USADO = re.compile(r"USAD[OA]S?|OPEN\s?BOX|SEMI\s?-?\s?NUEV[OA]S?|REACONDICIONAD[OA]S?|\bLIKE\s?NEW\b|\bUSED\b")


def normalizar(r: Renglon) -> Resultado:
    t = _t(r)
    s = _sin_tildes(r.seccion.upper())
    if RE_USADO.search(s) or RE_USADO.search(t):
        return Resultado(ignorado="usado u open box: no entra en las listas")
    estado = "nuevo"
    if "CPO" in t or "CPO" in s:
        estado = "cpo"
    elif "TESTER" in t or "TESTER" in s and "IPHONE" in s:
        estado = "tester"
    repetido = re.search(r"CODIGO REPETIDO (\S+)", r.descripcion)
    if repetido:
        return Resultado(pendiente=f"el código {repetido.group(1)} aparece en productos distintos. Queda fuera hasta confirmar")
    if "IPAD" in t and re.search(r"\b5\s?(TA|TH)\s?GEN", t):
        return Resultado(ignorado="iPad 5ta generación: modelo viejo, no entra (Fiamma, 22/12)")
    if estado != "nuevo":
        # Regla del 22/12 (Fiamma): tester, CPO y usados no entran en ninguna lista.
        return Resultado(ignorado="tester o CPO: no entra en las listas")
    apple_seccion = "APPLE" in s or "IPHONE" in s
    minimo = next((a for a in r.atributos if a.startswith("MINIMO ")), None)
    if minimo:
        res = normalizar(Renglon(r.seccion, r.descripcion, [a for a in r.atributos if a != minimo],
                                 r.precio, r.colores, r.por_cantidad, r.original))
        if res.producto:
            # Un precio por 10 o más no es comparable con el precio por unidad: va solo a "costo por cantidad".
            res.producto.avisos.append(f"se vende desde {minimo.split()[1]} unidades: va solo a costo por cantidad, no se compara")
        return res
    if "A PEDIDO" in t:
        res = normalizar(Renglon(r.seccion, r.descripcion, [a for a in r.atributos if a != "A PEDIDO"],
                                 r.precio, r.colores, r.por_cantidad, r.original))
        if res.producto:
            res.producto.avisos.append("a pedido: consultar disponibilidad antes de confirmar")
        return res
    if "IPHONE" in t or ("IPHONE" in s and re.match(r"^\s*(DUO|\d{2})\b", r.descripcion.upper())):
        return _iphone(r, t, estado)
    if "AIRPODS" in t:
        return _airpods(r, t)
    if "PENCIL" in t:
        nombre = "Apple Pencil Pro" if "PRO" in t else ("Apple Pencil USB-C" if re.search(r"USB-?C", t) else None)
        if not nombre:
            m = re.search(r"PENCIL\s?(\d)", t)
            nombre = f"Apple Pencil {m.group(1)}" if m else None
        if not nombre:
            return Resultado(pendiente="no se reconoce el modelo de Apple Pencil")
        return Resultado(Producto("accesorios_apple", nombre, "", tipo="pencil"))
    if "AIRTAG" in t:
        pack = " (pack x4)" if re.search(r"X\s?4|PACK", t) else ""
        return Resultado(Producto("accesorios_apple", f"AirTag{pack}", "", tipo="airtag"))
    if "MAGIC MOUSE" in t:
        # Como la lista de Juan: "Magic Mouse USB-C" y el color aparte ("MAGIC MOUSE WHITE")
        color = "" if r.colores.strip() else next((c.title() for c in ("WHITE", "BLACK") if re.search(rf"\b{c}\b", t)), "")
        return Resultado(Producto("accesorios_apple", "Magic Mouse USB-C", "", tipo="magic_mouse", color=color))
    if re.search(r"MAGIC\s?KEY", t):
        # "MAGIC KEY IPAD PRO 13" (Gabriel) es un teclado, no un iPad
        t = re.sub(r"MAGIC\s?KEY(BOARD)?\b", "MAGIC KEYBOARD", t).replace('"', "")
        # Como la lista de Juan: "Magic Keyboard iPad Pro 13 · Black" (el color aparte)
        color = ""
        if not r.colores.strip():
            m = re.search(r"\b(WHITE|BLACK)\b", t)
            if m:
                color, t = m.group(1).title(), re.sub(rf"\s*\b{m.group(1)}\b", "", t)
        nombre = re.sub(r"\bIpad\b", "iPad", _titulo(_sin_marcas(t)).strip())
        return Resultado(Producto("accesorios_apple", nombre, "", tipo="magic_keyboard", color=color))
    d = r.descripcion.upper().strip()
    adaptador = bool(re.search(r"ADAPTER|ADAPTADOR|\b\d{2,3}\s?W\b", d)) and "CABLE" not in d
    if d.startswith("CABLE") or ("CABLE" in s and not d.startswith("CARGADOR") and not adaptador):
        return _cable(r, t, apple="APPLE" in t or ("ORIGINAL" in s and "SAMSUNG" not in t))
    if d.startswith("CARGADOR") or adaptador and not _es_equipo(t) or ("CARGADOR" in s and not _es_equipo(t)):
        return _cargador(r, t, s)
    if "WATCH" in t and "APPLE" in t or "APPLE WATCH" in s:
        return _watch(r, t)
    if "IPAD" in t:
        return _ipad(r, t)
    if "MACBOOK" in t or re.search(r"\bMAC\b", t) or "MAC" in s:
        return _mac(r, t)
    if "SAMSUNG" in t or s.startswith("SAMSUNG"):
        if "TABLET" in t:
            return Resultado(Producto("tablets", _titulo(_sin_marcas(t)), ""))
        if "WATCH" in t or "BUDS" in t:
            cat = "audio" if "BUDS" in t else "samsung"
            return Resultado(Producto(cat, _titulo(_sin_marcas(t)), ""))
        return _samsung(r, t)
    cat = _categoria_generica(t, s)
    if not cat:
        return Resultado(pendiente="no se sabe en qué categoría va")
    if cat == "consolas":
        consola = _consola(r, t)
        if consola:
            return consola
    nombre = _sin_marcas(t)
    avisos = []
    if cat == "xiaomi":
        # Mismo equipo escrito distinto: "NOTE 17 PRO" = "Redmi Note 17 Pro"; "8GB + 512GB" = "8/512GB"
        nombre = re.sub(r"^(?!XIAOMI)", "XIAOMI ", nombre.strip())
        nombre = re.sub(r"\bXIAOMI\s+NOTE\b", "XIAOMI REDMI NOTE", nombre)
        if re.search(r"\bXIAOMI\s+X\d", nombre):
            nombre = re.sub(r"\bXIAOMI\s+X(\d)", r"XIAOMI POCO X\1", nombre)
            avisos.append("decía 'Xiaomi X..': se tomó como Poco X..")
        nombre = re.sub(r"\b(\d{1,2})\s?GB\s*\+\s*(\d+)\s?(GB|TB)\b", r"\1/\2\3", nombre)
    nombre = re.sub(r"\bS/CARG\b", "(sin cargador)", nombre)
    nombre = re.sub(r"\bC/CARG\b", "(con cargador)", nombre)
    nombre = re.sub(r"\b(\d+)/(\d+)\b(?!\s?(GB|TB))", r"\1/\2GB", nombre)
    tipo = "joystick" if "JOYSTICK" in t else ("cargador" if "CARGADOR" in t else "equipo")
    if cat == "consolas" and "NINTENDO SWITCH 2" in nombre and "MARIO KART" in nombre:
        return Resultado(Producto(cat, "Nintendo Switch 2 (Mario Kart)", ""))
    return Resultado(Producto(cat, _titulo(nombre), "", tipo=tipo, avisos=avisos))
