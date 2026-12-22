"""Leer los mensajes de WhatsApp de la Mac, con un archivo de prueba que tiene la misma estructura."""
import re
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from motor import whatsapp_mac as w
from tests.test_bandeja import DIA, _entrar, _guardados, _lista

HOY = date.fromisoformat(DIA)
RICKY, CORAL, MAMA = "549111@s.whatsapp.net", "120363@g.us", "549222@s.whatsapp.net"


@pytest.fixture
def archivo(tmp_path, monkeypatch):
    ruta = tmp_path / "carpeta con espacios" / "ChatStorage.sqlite"
    ruta.parent.mkdir()
    con = sqlite3.connect(ruta)
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript("""
        CREATE TABLE ZWACHATSESSION (Z_PK INTEGER PRIMARY KEY, ZSESSIONTYPE INTEGER, ZCONTACTJID VARCHAR, ZPARTNERNAME VARCHAR);
        CREATE TABLE ZWAMEDIAITEM (Z_PK INTEGER PRIMARY KEY, ZTITLE VARCHAR);
        CREATE TABLE ZWAMESSAGE (Z_PK INTEGER PRIMARY KEY, ZISFROMME INTEGER, ZMESSAGETYPE INTEGER, ZCHATSESSION INTEGER,
                                 ZMEDIAITEM INTEGER, ZMESSAGEDATE TIMESTAMP, ZTEXT VARCHAR);
        INSERT INTO ZWAMEDIAITEM VALUES (1, 'iPhone 16 128GB USD 800'), (2, NULL);""")
    con.executemany("INSERT INTO ZWACHATSESSION VALUES (?,?,?,?)", [
        (1, 0, RICKY, "Ricky"), (2, 1, CORAL, "Coral Listas"), (3, 0, MAMA, "Mamá"), (4, 3, "status@broadcast", None), (5, 3, "77@lid.status", "Mamá")])

    def poner(chat, hora, texto, mio=0, tipo=0, media=None, dia=HOY):
        h, m = map(int, hora.split(":"))
        cuando = w._segundos(datetime(dia.year, dia.month, dia.day, h, m, tzinfo=w.ARGENTINA))
        con.execute("INSERT INTO ZWAMESSAGE (ZISFROMME,ZMESSAGETYPE,ZCHATSESSION,ZMEDIAITEM,ZMESSAGEDATE,ZTEXT) VALUES (?,?,?,?,?,?)",
                    (mio, tipo, chat, media, cuando, texto))
        con.commit()
    poner(1, "09:00", _lista("2026-12-22_8-ip-ricky_01.txt"))
    poner(1, "09:01", "dale", mio=1)
    poner(1, "23:59", "iPhone 17 256GB USD 900", dia=HOY - timedelta(days=1))
    poner(2, "00:05", _lista("2026-12-22_6-coral_02_ps5.txt"))
    poner(2, "10:00", None, tipo=1, media=1)
    poner(2, "10:01", None, tipo=1, media=2)
    poner(3, "11:00", "SECRETO " * 60)
    poner(4, "11:30", "estado")
    poner(5, "11:30", "estado")
    monkeypatch.setattr(w, "ARCHIVO", ruta)
    monkeypatch.setattr(w, "datetime", _Reloj)
    yield poner
    con.close()


class _Reloj(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 12, 22, 19, 0, tzinfo=tz)


def test_trae_solo_lo_recibido_ese_dia_en_los_chats_elegidos(archivo):
    ms, fotos = w.mensajes({RICKY: 8, CORAL: 6}, HOY)
    assert [(m.proveedor, m.contacto, m.hora) for m in ms] == [
        (6, "Coral Listas", "00:05:00"), (8, "Ricky", "09:00:00"), (6, "Coral Listas", "10:00:00")]
    assert ms[1].texto == _lista("2026-12-22_8-ip-ricky_01.txt")
    assert ms[2].texto == "iPhone 16 128GB USD 800"  # texto al pie de la foto
    assert fotos == {"Coral Listas": 1}
    assert w.mensajes({}, HOY) == ([], {})


def test_lista_de_chats(archivo):
    cs = w.chats()
    assert {(c.nombre, c.tipo, c.largos) for c in cs} == {("Ricky", "chat", 1), ("Coral Listas", "grupo", 1), ("Mamá", "chat", 1)}
    assert w.ultimo_recibido().strftime("%H:%M") == "11:30"


def test_no_modifica_el_archivo(archivo):
    with pytest.raises(w.NoSePuedeLeer):
        w._consultar("DELETE FROM ZWAMESSAGE")
    assert len(w.chats()) == 3


def test_errores_explicados(tmp_path, monkeypatch):
    monkeypatch.setattr(w, "ARCHIVO", tmp_path / "no.sqlite")
    with pytest.raises(w.NoSePuedeLeer, match="No encuentro"):
        w.chats()
    sqlite3.connect(tmp_path / "otro.sqlite").execute("CREATE TABLE x (y)")
    monkeypatch.setattr(w, "ARCHIVO", tmp_path / "otro.sqlite")
    with pytest.raises(w.NoSePuedeLeer, match="cambió la forma"):
        w.chats()


def _tildados(html):
    return re.findall(r'name="(msj_\d+)" value="1" checked', html)


def test_elegir_chats_y_traer(archivo, tmp_path, monkeypatch):
    datos = tmp_path / "datos"
    c, csrf = _entrar(datos, monkeypatch)
    assert "Traer de WhatsApp" in c.get("/").get_data(as_text=True)
    assert c.post("/whatsapp/traer", data={"csrf": csrf, "fecha": DIA}).location.endswith("/whatsapp")
    html = c.get("/whatsapp").get_data(as_text=True)
    assert "Mamá" in html and "SECRETO" not in html
    c.post("/whatsapp", data={"csrf": csrf, "chat": [RICKY, CORAL, MAMA], "proveedor": ["8", "6", ""]})
    assert w.leer_elegidos(datos) == {RICKY: 8, CORAL: 6}  # del resto no se guarda nada
    html = c.post("/whatsapp/traer", data={"csrf": csrf, "fecha": DIA}).get_data(as_text=True)
    assert "SECRETO" not in html and "al día hasta el 22/12 a las 11:30" in html and "Coral Listas (1)" in html
    assert "Kondor" in html.split("Sin mensajes ese día:")[1][:200]

    def cargar(html):
        import html as h
        mensajes = h.unescape(re.search(r'name="mensajes" value="([^"]*)"', html).group(1))
        provs = {n: v for n, v in re.findall(r'<select id="g(\d+)".*?<option value="(\d)" selected>', html, re.S)}
        return c.post("/cargar", data={"csrf": csrf, "fecha": DIA, "mensajes": mensajes, **{f"prov_{n}": v for n, v in provs.items()},
                                       **{t: "1" for t in _tildados(html)}})
    assert len(_tildados(html)) == 3 and cargar(html).status_code == 302
    assert [p for p, _ in _guardados(datos)] == ["6", "6", "8"] and not (datos / "contactos.json").exists()
    # a la tarde llega algo nuevo: solo eso viene tildado
    archivo(1, "17:00", _lista("2026-12-22_8-ip-ricky_02_ps5.txt"))
    html = c.post("/whatsapp/traer", data={"csrf": csrf, "fecha": DIA}).get_data(as_text=True)
    assert len(_tildados(html)) == 1 and html.count("ya cargado") == 3
    assert cargar(html).status_code == 302 and len(_guardados(datos)) == 4


def test_solo_desde_la_misma_mac(archivo, tmp_path, monkeypatch):
    c, csrf = _entrar(tmp_path / "datos", monkeypatch)
    otra = {"environ_base": {"REMOTE_ADDR": "192.168.0.9"}}
    assert c.get("/whatsapp", **otra).status_code == 403
    assert c.post("/whatsapp/traer", data={"csrf": csrf, "fecha": DIA}, **otra).status_code == 403
    assert "Traer de WhatsApp" not in c.get("/", **otra).get_data(as_text=True)
