"""La página: entrar, pegar listas, revisar, aprobar y descargar."""
import importlib
import re
from pathlib import Path

LISTAS = Path(__file__).parent / "listas"


def _app(tmp_path, monkeypatch):
    monkeypatch.setenv("USUARIOS", "juan:clave1;fiamma:clave2")
    monkeypatch.setenv("DATOS", str(tmp_path))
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
