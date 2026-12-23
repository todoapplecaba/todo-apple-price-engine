"""La página: entrar, pegar listas, revisar, aprobar y descargar."""
import importlib
import re
from pathlib import Path

LISTAS = Path(__file__).parent / "listas"


def _app(tmp_path, monkeypatch):
    monkeypatch.setenv("USUARIOS", "juan:clave1;fiamma:clave2")
    monkeypatch.setenv("DATOS", str(tmp_path))
    # Nunca el iCloud real de la Mac (y fuera de DATOS)
    monkeypatch.setenv("RESPALDO", str(tmp_path.parent / (tmp_path.name + "-respaldo")))
    import web.app as m
    importlib.reload(m)
    m.app.config["TESTING"] = True
    return m.app.test_client()


def _csrf(html: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def test_sin_login_no_entra(tmp_path, monkeypatch):
    c = _app(tmp_path, monkeypatch)
    assert c.get("/").status_code == 302
    assert c.post("/entrar", data={"usuario": "juan", "clave": "mal"}).status_code == 200
    assert c.get("/").status_code == 302


def test_flujo_completo(tmp_path, monkeypatch):
    c = _app(tmp_path, monkeypatch)
    c.post("/entrar", data={"usuario": "Fiamma", "clave": "clave2"})
    inicio = c.get("/").get_data(as_text=True)
    assert "Yoni" in inicio and "Kondor" in inicio
    r = c.post("/procesar", data={
        "csrf": _csrf(inicio), "fecha": "2026-12-21",
        "lista_2": (LISTAS / "2026-12-21_2-yoni_01.txt").read_text(encoding="utf-8"),
        "lista_5": (LISTAS / "2026-12-21_5-cesar-mieres_01.txt").read_text(encoding="utf-8"),
    })
    assert r.status_code == 302
    pagina = c.get("/dia/2026-12-21").get_data(as_text=True)
    assert "Borrador" in pagina and "se tomó el último" in pagina
    # antes de aprobar no se puede descargar
    assert c.get("/dia/2026-12-21/archivo/Lista mayorista 2026-12-21.txt").status_code == 403
    c.post("/dia/2026-12-21/aprobar", data={"csrf": _csrf(pagina)})
    pagina = c.get("/dia/2026-12-21").get_data(as_text=True)
    assert "Aprobadas por Fiamma" in pagina
    txt = c.get("/dia/2026-12-21/archivo/Lista mayorista 2026-12-21.txt")
    assert txt.status_code == 200 and "IPHONE NUEVOS" in txt.get_data(as_text=True)
    assert c.get("/dia/2026-12-21/archivo/..%2Festados%2F2026-12-21.json").status_code == 404
    assert "2026-12-21" in c.get("/historial").get_data(as_text=True)
    # la lista pegada queda guardada tal cual
    assert (tmp_path / "entradas" / "2026-12-21").exists()


def test_sin_csrf_no_procesa(tmp_path, monkeypatch):
    c = _app(tmp_path, monkeypatch)
    c.post("/entrar", data={"usuario": "juan", "clave": "clave1"})
    assert c.post("/procesar", data={"fecha": "2026-12-21", "lista_2": "x"}).status_code == 400


def test_respaldo_copia_los_datos(tmp_path, monkeypatch):
    import web.app as w
    datos = tmp_path / "datos"; (datos / "historial").mkdir(parents=True)
    (datos / "historial" / "precios.json").write_text("{}")
    monkeypatch.setattr(w, "DATOS", datos)
    monkeypatch.setattr(w, "RESPALDO", tmp_path / "icloud")
    assert w.respaldar()
    assert (tmp_path / "icloud" / "datos" / "historial" / "precios.json").exists()
    monkeypatch.setattr(w, "RESPALDO", None)
    assert not w.respaldar()


def test_primera_vez_elige_contrasenas_en_la_pagina(tmp_path, monkeypatch):
    import web.app as w
    archivo = tmp_path / "usuarios.json"
    monkeypatch.setattr(w, "ARCHIVO_USUARIOS", archivo)
    monkeypatch.setattr(w, "USUARIOS", {})
    c = w.app.test_client()
    r = c.get("/")
    assert r.status_code == 302 and "/primera-vez" in r.location
    html = c.get("/primera-vez").get_data(as_text=True)
    csrf = html.split('name="csrf" value="')[1].split('"')[0]
    r = c.post("/primera-vez", data={"csrf": csrf, "juan_1": "abcd", "juan_2": "abce", "fiamma_1": "wxyz", "fiamma_2": "wxyz"})
    assert "no son iguales" in r.get_data(as_text=True) and not archivo.exists()
    r = c.post("/primera-vez", data={"csrf": csrf, "juan_1": "abcd", "juan_2": "abcd", "fiamma_1": "wxyz", "fiamma_2": "wxyz"})
    assert r.status_code == 302 and archivo.exists() and "abcd" not in archivo.read_text()
    r = c.post("/entrar", data={"usuario": "fiamma", "clave": "wxyz"})
    assert r.status_code == 302 and r.location.endswith("/")


def test_archivo_viejo_de_contrasenas_sigue_andando(tmp_path, monkeypatch):
    import web.app as w
    archivo = tmp_path / "usuarios.txt"
    archivo.write_text("juan:abcd;fiamma:wxyz")
    monkeypatch.setattr(w, "ARCHIVO_USUARIOS", archivo)
    u = w._leer_archivo_usuarios()
    assert set(u) == {"juan", "fiamma"} and w.check_password_hash(u["fiamma"], "wxyz")


def test_respaldo_no_deja_valiendo_una_aprobacion_vieja(tmp_path, monkeypatch):
    # Si se vuelve a procesar un día ya aprobado, la aprobación del respaldo de iCloud tampoco vale más
    import web.app as w
    datos, icloud = tmp_path / "datos", tmp_path / "icloud"
    (datos / "salidas" / "2026-12-22").mkdir(parents=True)
    (datos / "salidas" / "2026-12-22" / "aprobado.json").write_text('{"por": "fiamma"}')
    monkeypatch.setattr(w, "DATOS", datos)
    monkeypatch.setattr(w, "RESPALDO", icloud)
    assert w.respaldar()
    (datos / "salidas" / "2026-12-22" / "aprobado.json").unlink()
    assert w.respaldar()
    dia = icloud / "datos" / "salidas" / "2026-12-22"
    assert not (dia / "aprobado.json").exists() and (dia / "aprobado-anterior.json").exists()


def test_respaldo_no_toca_un_dia_que_falta_en_la_mac(tmp_path, monkeypatch):
    import web.app as w
    icloud = tmp_path / "icloud"
    (icloud / "datos" / "salidas" / "2026-12-20").mkdir(parents=True)
    (icloud / "datos" / "salidas" / "2026-12-20" / "aprobado.json").write_text('{"por": "juan"}')
    (tmp_path / "datos" / "salidas").mkdir(parents=True)
    monkeypatch.setattr(w, "DATOS", tmp_path / "datos")
    monkeypatch.setattr(w, "RESPALDO", icloud)
    assert w.respaldar()
    assert (icloud / "datos" / "salidas" / "2026-12-20" / "aprobado.json").exists()


def test_las_pruebas_no_usan_el_respaldo_real(tmp_path, monkeypatch):
    m = _app(tmp_path, monkeypatch)
    import web.app as w
    assert w.RESPALDO and tmp_path.name in str(w.RESPALDO) and not str(w.RESPALDO).startswith(str(tmp_path) + "/")
