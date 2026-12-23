"""Entrada desde la aplicación WhatsApp de la Mac.

WhatsApp guarda en la Mac una copia de los mensajes. Acá se la abre SOLO en modo lectura y se traen
únicamente los mensajes recibidos en los chats que Juan y Fiamma eligieron. No se conecta a WhatsApp,
no envía nada y no copia el archivo. No es una vía oficial: si WhatsApp cambia el archivo, se avisa
y se sigue pegando a mano.
"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .bandeja import Mensaje

ARCHIVO = Path(os.environ.get("WHATSAPP_ARCHIVO") or Path.home() / "Library" / "Group Containers"
               / "group.net.whatsapp.WhatsApp.shared" / "ChatStorage.sqlite")
ARGENTINA = timezone(timedelta(hours=-3))
_EPOCA = 978307200  # WhatsApp cuenta los segundos desde el 1/1/2001
_FOTO_O_VIDEO = (1, 2)


class NoSePuedeLeer(Exception):
    """El mensaje explica en castellano qué pasó y se muestra tal cual."""


@dataclass
class Chat:
    id: str
    nombre: str
    tipo: str
    ultimo: datetime
    largos: int  # mensajes recibidos largos en los últimos días: donde suelen venir las listas


def disponible() -> bool:
    return ARCHIVO.exists()


def _consultar(sql: str, parametros=()) -> list[tuple]:
    if not disponible():
        raise NoSePuedeLeer("No encuentro los mensajes de WhatsApp en esta Mac. Abrí la aplicación WhatsApp y "
                            "fijate que esté vinculada al teléfono de Juan.")
    try:
        with closing(sqlite3.connect(ARCHIVO.absolute().as_uri() + "?mode=ro", uri=True, timeout=5)) as con:
            return con.execute(sql, parametros).fetchall()
    except sqlite3.Error as e:
        detalle = str(e)
        if "no such" in detalle:
            texto = "WhatsApp cambió la forma de guardar los mensajes y ya no los puedo leer."
        elif "locked" in detalle or "busy" in detalle:
            texto = "WhatsApp está ocupado guardando mensajes. Probá de nuevo en un minuto."
        else:
            texto = "La Mac no me deja leer los mensajes de WhatsApp. Fijate que la aplicación esté abierta."
        raise NoSePuedeLeer(f"{texto} Mientras tanto, podés pegarlos a mano. (Detalle: {detalle})") from e


def _momento(segundos: float) -> datetime:
    return datetime.fromtimestamp(segundos + _EPOCA, ARGENTINA)


def _segundos(momento: datetime) -> float:
    return momento.timestamp() - _EPOCA


def _tipo(jid: str) -> str:
    for final, tipo in (("@g.us", "grupo"), ("@newsletter", "canal"), ("@broadcast", "difusión")):
        if jid.endswith(final):
            return tipo
    return "chat"


def chats(dias: int = 14, incluir: tuple[str, ...] = ()) -> list[Chat]:
    """Chats con mensajes recibidos hace poco, más los ya elegidos. No lee el texto de ningún mensaje."""
    desde = _segundos(datetime.now(ARGENTINA) - timedelta(days=dias))
    filas = _consultar(
        "SELECT s.ZCONTACTJID, s.ZPARTNERNAME, max(m.ZMESSAGEDATE), "
        "sum(CASE WHEN length(m.ZTEXT) > 300 AND m.ZMESSAGEDATE >= ? THEN 1 ELSE 0 END) "
        "FROM ZWACHATSESSION s JOIN ZWAMESSAGE m ON m.ZCHATSESSION = s.Z_PK "
        "WHERE m.ZISFROMME = 0 AND s.ZCONTACTJID IS NOT NULL AND s.ZCONTACTJID NOT LIKE '%status%' "  # estados/historias
        "GROUP BY s.Z_PK", (desde,))
    return sorted((Chat(jid, nombre or jid.split("@")[0], _tipo(jid), _momento(ultimo), largos or 0)
                   for jid, nombre, ultimo, largos in filas
                   if ultimo is not None and (ultimo >= desde or jid in incluir)),
                  key=lambda c: (c.largos == 0, -c.ultimo.timestamp()))


def ultimo_recibido() -> datetime | None:
    """Hasta cuándo está al día la copia de esta Mac."""
    valor = _consultar("SELECT max(ZMESSAGEDATE) FROM ZWAMESSAGE WHERE ZISFROMME = 0")[0][0]
    return _momento(valor) if valor is not None else None


def mensajes(elegidos: dict[str, int], dia: date) -> tuple[list[Mensaje], dict[str, int]]:
    """Mensajes recibidos ese día en los chats elegidos, y cuántas fotos o videos sin texto mandó cada chat."""
    if not elegidos:
        return [], {}
    inicio = datetime(dia.year, dia.month, dia.day, tzinfo=ARGENTINA)
    marcas = ",".join("?" * len(elegidos))
    filas = _consultar(
        "SELECT s.ZCONTACTJID, s.ZPARTNERNAME, m.ZMESSAGEDATE, m.ZMESSAGETYPE, m.ZTEXT, i.ZTITLE "
        "FROM ZWAMESSAGE m JOIN ZWACHATSESSION s ON m.ZCHATSESSION = s.Z_PK "
        "LEFT JOIN ZWAMEDIAITEM i ON m.ZMEDIAITEM = i.Z_PK "
        f"WHERE m.ZISFROMME = 0 AND s.ZCONTACTJID IN ({marcas}) AND m.ZMESSAGEDATE >= ? AND m.ZMESSAGEDATE < ? "
        "ORDER BY m.ZMESSAGEDATE, m.Z_PK",
        (*elegidos, _segundos(inicio), _segundos(inicio + timedelta(days=1))))
    salida: dict[tuple[str, str], Mensaje] = {}
    fotos: dict[str, int] = {}
    for jid, nombre, cuando, tipo, texto, titulo in filas:
        nombre = nombre or jid.split("@")[0]
        es_foto = tipo in _FOTO_O_VIDEO
        texto = (texto or (titulo if es_foto else "") or "").strip()  # el texto al pie de una foto
        if not texto:
            if es_foto:
                fotos[nombre] = fotos.get(nombre, 0) + 1
            continue
        momento = _momento(cuando)
        salida.pop((jid, texto), None)  # reenviado: cuenta la última vez
        salida[jid, texto] = Mensaje(texto, nombre, momento.date().isoformat(), momento.strftime("%H:%M:%S"), elegidos[jid])
    return list(salida.values()), fotos


def leer_elegidos(datos: Path) -> dict[str, int]:
    """Chat -> número de proveedor. Solo se guardan los chats elegidos."""
    archivo = datos / "whatsapp_chats.json"
    return json.loads(archivo.read_text(encoding="utf-8")) if archivo.exists() else {}


def guardar_elegidos(datos: Path, elegidos: dict[str, int]) -> None:
    datos.mkdir(parents=True, exist_ok=True)
    temporal = datos / "whatsapp_chats.json.tmp"
    temporal.write_text(json.dumps(elegidos, indent=1), encoding="utf-8")
    temporal.replace(datos / "whatsapp_chats.json")
