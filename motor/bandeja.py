"""Bandeja: separa lo que se copia de WhatsApp en mensajes y dice de qué contacto es cada uno.

Es la única puerta de entrada al motor. Hoy los mensajes llegan pegados a mano; cualquier otra
entrada futura solo tiene que devolver una lista de Mensaje. Acá no se interpretan precios.

Al copiar varios mensajes juntos, WhatsApp pone la hora y el nombre delante de cada uno:
    [10:31, 22/12/2026] Yoni BMe: ...        (WhatsApp Web)
    [22/12/26, 10:31:05] Yoni BMe: ...       (Mac, y chats exportados desde iPhone)
    22/12/2026, 10:31 - Yoni BMe: ...        (chats exportados desde Android)
Si se copia un solo mensaje no viene nada de eso: queda sin contacto y lo elige la persona.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path

_FECHA = r"(?P<f1>\d{1,2})[/.-](?P<f2>\d{1,2})[/.-](?P<anio>\d{4}|\d{2})"
_HORA = r"(?P<h>\d{1,2}):(?P<m>\d{2})(?::(?P<s>\d{2}))?\s*(?P<ap>[ap]\.?\s?m\.?)?"
_NOMBRE = r"(?P<nombre>[^:\n]{1,80}?):(?:\s|$)"
ENCABEZADOS = [re.compile(p, re.I) for p in (
    rf"^\[{_HORA},?\s+{_FECHA}\]\s*{_NOMBRE}",
    rf"^\[{_FECHA},?\s+{_HORA}\]\s*{_NOMBRE}",
    rf"^{_FECHA},?\s+{_HORA}\s+-\s+{_NOMBRE}",
)]
_INVISIBLES = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\u2066\u2067\u2068\u2069\ufeff"))
# Palabras de los nombres de proveedores que no alcanzan para sugerir uno.
_GENERICAS = {"mayorista", "import", "imports", "blanco", "apple", "store"}


@dataclass
class Mensaje:
    texto: str
    contacto: str = ""  # vacío si WhatsApp no lo incluyó
    fecha: str = ""     # AAAA-MM-DD
    hora: str = ""      # HH:MM:SS
    proveedor: int = 0  # si la entrada ya sabe de quién es (chats elegidos de WhatsApp)


def _limpio(s: str) -> str:
    return re.sub(r"[\u00a0\u202f]", " ", s.translate(_INVISIBLES))


def _encabezado(linea: str):
    for patron in ENCABEZADOS:
        m = patron.match(linea)
        if m:
            return m
    return None


def _hora(m) -> str:
    h = int(m["h"])
    if m["ap"]:
        h = h % 12 + (12 if m["ap"].lower().startswith("p") else 0)
    return f"{h:02d}:{m['m']}:{m['s'] or '00'}"


def _fecha(m, mes_primero: bool) -> str:
    dia, mes = (int(m["f2"]), int(m["f1"])) if mes_primero else (int(m["f1"]), int(m["f2"]))
    anio = int(m["anio"])
    try:
        return date(anio + 2000 if anio < 100 else anio, mes, dia).isoformat()
    except ValueError:
        return ""


def _mes_primero(encabezados: list, dia: str) -> bool:
    """Una Mac en inglés escribe 12/22/26. Se decide para todo lo pegado junto, no mensaje por mensaje."""
    if any(int(m["f1"]) > 12 for m in encabezados):
        return False
    if any(int(m["f2"]) > 12 for m in encabezados):
        return True
    fechas = {_fecha(m, False) for m in encabezados}
    return dia not in fechas and dia in {_fecha(m, True) for m in encabezados}


def separar(pegado: str, dia: str) -> list[Mensaje]:
    """Mensajes en orden de hora. `dia` (AAAA-MM-DD) solo sirve para entender fechas como 11/12."""
    bloques: list[tuple] = [(None, [])]
    for linea in pegado.splitlines():
        limpia = _limpio(linea)
        m = _encabezado(limpia)
        if m:
            bloques.append((m, [limpia[m.end():]]))
        else:
            bloques[-1][1].append(linea)
    mes_primero = _mes_primero([m for m, _ in bloques if m], dia)
    unicos: dict[tuple[str, str], Mensaje] = {}
    for m, lineas in bloques:
        texto = "\n".join(lineas).strip()
        if not texto:
            continue
        msj = Mensaje(texto, m["nombre"].strip(), _fecha(m, mes_primero), _hora(m)) if m else Mensaje(texto)
        clave = (clave_contacto(msj.contacto), texto)
        previo = unicos.get(clave)
        # El mismo texto repetido entra una vez, con la hora del último envío.
        if previo is None or (msj.fecha, msj.hora) >= (previo.fecha, previo.hora):
            unicos[clave] = msj
    return sorted(unicos.values(), key=lambda x: (x.fecha, x.hora))


def clave_contacto(nombre: str) -> str:
    s = unicodedata.normalize("NFKC", _limpio(nombre)).strip().lstrip("~").strip()
    return re.sub(r"\s+", " ", s).casefold()


def _palabras(s: str) -> set[str]:
    s = unicodedata.normalize("NFD", s.casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return {p for p in re.findall(r"[a-z]+", s) if len(p) >= 4} - _GENERICAS


def sugerir(contacto: str, proveedores: list[dict]) -> int | None:
    """Proveedor cuyo nombre se parece al del contacto. Es solo una ayuda: siempre se confirma."""
    hallados = [p["id"] for p in proveedores if _palabras(contacto) & _palabras(p["nombre"])]
    return hallados[0] if len(hallados) == 1 else None


def leer_contactos(datos: Path) -> dict[str, int]:
    """Contacto -> número de proveedor; 0 = no es un proveedor."""
    archivo = datos / "contactos.json"
    if not archivo.exists():
        return {}
    return {k: int(v) for k, v in json.loads(archivo.read_text(encoding="utf-8")).items()}


def guardar_contactos(datos: Path, nuevos: dict[str, int]) -> None:
    todos = {**leer_contactos(datos), **{clave_contacto(k): v for k, v in nuevos.items()}}
    datos.mkdir(parents=True, exist_ok=True)
    temporal = datos / "contactos.json.tmp"
    temporal.write_text(json.dumps(todos, ensure_ascii=False, indent=1), encoding="utf-8")
    temporal.replace(datos / "contactos.json")
