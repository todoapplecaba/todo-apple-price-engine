"""Bandeja: separar lo pegado de WhatsApp, reconocer el contacto y sumar los mensajes del día."""
import json
import re
from datetime import date
from pathlib import Path

import pytest

from motor import __main__ as principal
from motor.bandeja import guardar_contactos, leer_contactos, separar, sugerir
from motor.precios import cargar_reglas
from tests.test_web import _app, _csrf

LISTAS = Path(__file__).parent / "listas"
DIA = "2026-12-22"


def _lista(nombre):
    return (LISTAS / nombre).read_text(encoding="utf-8").strip()


@pytest.mark.parametrize("encabezado", [
    "[10:31, 22/12/2026] {}: ", "[22/12/26, 10:31:00] {}: ", "\u200e[22/12/26, 10:31:00] {}: ",
    "22/12/2026, 10:31 - {}: ", "[10:31 a. m., 22/12/2026] {}: ", "[12/22/26, 10:31:00\u202fAM] {}: ",
])
def test_separa_las_36_listas_reales_sin_cambiarles_nada(encabezado):
    archivos = sorted(LISTAS.glob("*.txt"))
    pegado = "\n".join(encabezado.format(f"Contacto {i}") + _lista(f.name) for i, f in enumerate(archivos))
    mensajes = separar(pegado, DIA)
    assert [m.texto for m in mensajes] == [_lista(f.name) for f in archivos]
    assert [m.contacto for m in mensajes] == [f"Contacto {i}" for i in range(len(archivos))]
    assert {(m.fecha, m.hora) for m in mensajes} == {(DIA, "10:31:00")}


def test_ninguna_lista_real_se_parte_si_no_trae_encabezado():
    for f in LISTAS.glob("*.txt"):
        assert [(m.texto, m.contacto) for m in separar(_lista(f.name), DIA)] == [(_lista(f.name), "")]


def test_hora_de_la_tarde_y_orden():
    ms = separar("[3:05 p. m., 22/12/2026] Yoni: b\n[12:10 a. m., 22/12/2026] Yoni: a", DIA)
    assert [(m.texto, m.hora) for m in ms] == [("a", "00:10:00"), ("b", "15:05:00")]


def test_fecha_ambigua_se_entiende_con_el_dia_elegido():
    assert separar("[12/11/26, 10:00:00] Yoni: a", "2026-11-12")[0].fecha == "2026-11-12"
    assert separar("[12/11/26, 10:00:00] Yoni: a", "2026-12-11")[0].fecha == "2026-12-11"


def test_sugerencias_y_contactos(tmp_path):
    provs = cargar_reglas()["proveedores"]
    assert sugerir("Cesar Mieres", provs) == 5 and sugerir("Di Electronics Ventas", provs) == 7
    assert sugerir("Juan", provs) is None and sugerir("Mayorista", provs) is None
    guardar_contactos(tmp_path, {"~ Yoni  BMe": 2})
    guardar_contactos(tmp_path, {"Mamá": 0})
    assert leer_contactos(tmp_path) == {"yoni bme": 2, "mamá": 0}


def _precio(datos, fragmento):
    filas = json.loads((datos / "historial" / f"{DIA}.json").read_text(encoding="utf-8"))
    return [f["mejor"] for f in filas if fragmento in f["producto"]]


def test_vale_el_ultimo_por_hora_aunque_se_pegue_antes(tmp_path, monkeypatch):
    monkeypatch.setattr(principal, "pdf_desde_html", lambda *a, **k: None)
    viejo, nuevo = "📱 iPhone 17\n256GB – USD 950 | Sage", "📱 iPhone 17\n256GB – USD 930 | Sage"
    dia = date.fromisoformat(DIA)
    principal.procesar(dia, [(8, nuevo)], tmp_path, detalles={(8, nuevo): {"hora": "16:00:00"}})
    principal.procesar(dia, [(8, viejo)], tmp_path, detalles={(8, viejo): {"hora": "10:00:00"}})
    assert _precio(tmp_path, "17") == [930]
    # si después vuelve a mandar el primero, ese pasa a ser el último
    principal.procesar(dia, [(8, viejo)], tmp_path, detalles={(8, viejo): {"hora": "18:00:00"}})
    assert _precio(tmp_path, "17") == [950]
    assert len(list((tmp_path / "entradas" / DIA).glob("*.txt"))) == 2


def _entrar(tmp_path, monkeypatch):
    c = _app(tmp_path, monkeypatch)
    c.post("/entrar", data={"usuario": "fiamma", "clave": "clave2"})
    return c, _csrf(c.get("/").get_data(as_text=True))


def _guardados(tmp_path):
    return sorted((f.name.split("-")[0], f.read_text(encoding="utf-8")) for f in (tmp_path / "entradas" / DIA).glob("*.txt"))


def test_pegar_todo_junto_en_la_pagina(tmp_path, monkeypatch):
    c, csrf = _entrar(tmp_path, monkeypatch)
    ricky, coral = _lista("2026-12-22_8-ip-ricky_01.txt"), _lista("2026-12-22_6-coral_02_ps5.txt")
    pegado = (f"[09:00, 22/12/2026] Ricky Ventas: {ricky}\n[09:05, 22/12/2026] Cora: {coral}\n"
              "[09:06, 22/12/2026] Juan: dale, gracias\n[18:00, 21/12/2026] Cora: iPhone 17 256GB USD 900").replace("\n", "\r\n")
    html = c.post("/repartir", data={"csrf": csrf, "fecha": DIA, "pegado": pegado}).get_data(as_text=True)
    assert "¿Es IP Ricky?" in html and "es del 21/12" in html and "sin precios" in html
    tildados = re.findall(r'name="(msj_\d+)" value="1" checked', html)
    assert len(tildados) == 2  # ni el saludo ni el del día anterior
    datos = {"csrf": csrf, "fecha": DIA, "pegado": pegado, **{t: "1" for t in tildados}}
    grupo = dict((n, g) for g, n in re.findall(r'<label for="g(\d+)">([^<]+)<', html))
    r = c.post("/cargar", data={**datos, f"prov_{grupo['Ricky Ventas']}": "8"})
    assert "Falta elegir el proveedor de: Cora." in r.get_data(as_text=True)
    assert not (tmp_path / "entradas").exists() and not (tmp_path / "contactos.json").exists()
    r = c.post("/cargar", data={**datos, f"prov_{grupo['Ricky Ventas']}": "8", f"prov_{grupo['Cora']}": "6",
                                f"prov_{grupo['Juan']}": "0"})
    assert r.status_code == 302 and _guardados(tmp_path) == [("6", coral), ("8", ricky)]
    assert "Borrador" in c.get(r.location).get_data(as_text=True)
    # la próxima vez ya los conoce
    html = c.post("/repartir", data={"csrf": csrf, "fecha": DIA, "pegado": pegado}).get_data(as_text=True)
    assert len(re.findall(r'<option value="[680]" selected>', html)) == 3
    # el mismo texto, pegado en la casilla del proveedor, no se duplica
    c.post("/procesar", data={"csrf": csrf, "fecha": DIA, "lista_8": ricky.replace("\n", "\r\n")})
    assert len(_guardados(tmp_path)) == 2


def test_un_mensaje_sin_contacto_pide_el_proveedor(tmp_path, monkeypatch):
    c, csrf = _entrar(tmp_path, monkeypatch)
    texto = _lista("2026-12-22_8-ip-ricky_01.txt")
    html = c.post("/repartir", data={"csrf": csrf, "fecha": DIA, "pegado": texto}).get_data(as_text=True)
    assert "Mensaje sin nombre de contacto" in html
    datos = {"csrf": csrf, "fecha": DIA, "pegado": texto, "msj_0": "1"}
    assert "Falta elegir" in c.post("/cargar", data=datos).get_data(as_text=True)
    assert "Falta elegir" in c.post("/cargar", data={**datos, "prov_0": "99"}).get_data(as_text=True)
    assert c.post("/cargar", data={**datos, "prov_0": "8"}).status_code == 302
    assert _guardados(tmp_path) == [("8", texto)] and leer_contactos(tmp_path) == {}


def test_el_texto_pegado_no_se_ejecuta_como_html(tmp_path, monkeypatch):
    c, csrf = _entrar(tmp_path, monkeypatch)
    html = c.post("/repartir", data={"csrf": csrf, "fecha": DIA, "pegado":
                  "[09:00, 22/12/2026] <b>x</b>: </textarea><script>alert(1)</script>"}).get_data(as_text=True)
    assert "<script>" not in html and "<b>x</b>" not in html


A = "📱 iPhone 17\n256GB – USD 950 | Sage . Black\n512GB – USD 1150 | Sage"
B = "📱 iPhone 17\n256GB – USD 940 | Sage"  # omite Black y 512


def _productos(tmp_path):
    filas = json.loads((tmp_path / "historial" / f"{DIA}.json").read_text(encoding="utf-8"))
    return sorted((f["producto"], f["color"], f["mejor"]) for f in filas)


@pytest.mark.parametrize("respuesta,cantidad", [("1", 1), ("0", 3)])
def test_reenvio_pregunta_si_es_la_lista_completa(tmp_path, monkeypatch, respuesta, cantidad):
    c, csrf = _entrar(tmp_path, monkeypatch)
    pegado = f"[09:00, 22/12/2026] Ricky: {A}\n[16:00, 22/12/2026] Ricky: {B}"
    datos = {"csrf": csrf, "fecha": DIA, "pegado": pegado, "msj_0": "1", "msj_1": "1", "prov_0": "8"}
    html = c.post("/cargar", data=datos).get_data(as_text=True)
    assert "decí qué es cada uno" in html and 'name="comp_1"' in html and 'name="comp_0"' not in html
    assert not (tmp_path / "entradas").exists()
    assert c.post("/cargar", data={**datos, "comp_1": respuesta}).status_code == 302
    productos = _productos(tmp_path)
    assert len(productos) == cantidad and 940 in [p[2] for p in productos]
    reporte = (tmp_path / "salidas" / DIA / "reporte.md").read_text(encoding="utf-8")
    assert ("ya no figuran" in reporte) == (respuesta == "1")
    # volver a procesar otro mensaje conserva la respuesta
    c.post("/procesar", data={"csrf": csrf, "fecha": DIA, "lista_6": _lista("2026-12-22_6-coral_02_ps5.txt")})
    assert len([p for p in _productos(tmp_path) if "17" in p[0]]) == cantidad


def test_mensajes_de_otra_categoria_no_preguntan(tmp_path, monkeypatch):
    c, csrf = _entrar(tmp_path, monkeypatch)
    partes = [_lista(f.name) for f in sorted(LISTAS.glob("2026-12-22_1-belgrano_0[1-7]*.txt"))]
    pegado = "\n".join(f"[09:0{i}, 22/12/2026] Belgrano: {t}" for i, t in enumerate(partes))
    datos = {"csrf": csrf, "fecha": DIA, "pegado": pegado, "prov_0": "1", **{f"msj_{i}": "1" for i in range(len(partes))}}
    assert c.post("/cargar", data=datos).status_code == 302
