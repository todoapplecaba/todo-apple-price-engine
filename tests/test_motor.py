"""Pruebas con listas reales de los proveedores (Kondor, César Mieres y Yoni)."""
from datetime import date
from pathlib import Path

from motor.__main__ import procesar
from motor.colores import leer_colores
from motor.lectura import leer_lista, limpiar_linea
from motor.normalizar import normalizar
from motor.precios import cargar_lista, cargar_reglas, ganancia

LISTAS = Path(__file__).parent / "listas"
REGLAS = cargar_reglas()


def _texto(nombre):
    return (LISTAS / nombre).read_text(encoding="utf-8")


def test_tachado_y_negrita_unicode():
    # Kondor: precio viejo tachado y precio nuevo en negrita unicode
    linea = "256GB · U̶$̶ ̶2̶.̶2̶0̶0̶ ➜ 𝗨$ 𝟮.𝟭𝟴𝟬 — Star White"
    assert limpiar_linea(linea) == "256GB · U$ 2.180 — Star White"


def test_kondor_formato_por_modelo():
    renglones, sin_leer = leer_lista(_texto("2026-12-18_3-kondor_01.txt"))
    assert not sin_leer
    duo = renglones[0]
    assert (duo.descripcion, duo.precio, duo.colores.strip()) == ("iPhone Duo 256GB", 2200, "Star White")
    assert len(renglones) == 21


def test_yoni_precio_en_otra_linea_y_cantidades():
    renglones, _ = leer_lista(_texto("2026-12-21_2-yoni_01.txt"))
    a56 = next(r for r in renglones if r.descripcion.startswith("A56"))
    assert a56.precio == 400 and a56.por_cantidad == {5: 390}
    pro = [r for r in renglones if r.descripcion == "17 PRO 256GB"]
    assert [(r.precio, r.colores) for r in pro] == [(1280, "Orange Blue"), (1300, "Silver")]


def test_colores_sin_separador():
    assert leer_colores("Star white Night Sky")[0] == ["Night Sky", "Star White"]
    assert leer_colores("PINK 87% A / PINK 89% A")[0] == ["Pink"]
    assert leer_colores("BLACK / GREEN / YELOW")[0] == ["Black", "Green", "Yellow"]


def test_reglas_confirmadas():
    r, _ = leer_lista(_texto("2026-12-21_5-cesar-mieres_01.txt"))
    por_desc = {x.descripcion: normalizar(x) for x in r}
    # LOC y ULTIMO se ignoran
    assert por_desc["IPHONE 16 128GB SIM/ESIM"].producto.nombre == "iPhone 16 128GB (SIM + eSIM)"
    # open box no entra
    assert por_desc["SAMSUNG A27 5G 8/256 (NEW/OPEN BOX)"].ignorado
    # MacBook de 13" con chip M sin decir Neo = Air
    y, _ = leer_lista(_texto("2026-12-21_2-yoni_01.txt"))
    mac = next(normalizar(x) for x in y if x.descripcion.startswith("MAC M5"))
    assert mac.producto.nombre == 'MacBook Air M5 13" 16/512GB'


def test_descuento_y_excepciones_de_yoni():
    carga = cargar_lista(_texto("2026-12-21_2-yoni_01.txt"), 2, "2026-12-21", REGLAS)
    netos = {(c.grupo, c.variante, c.color): c.neto for c in carga.costos}
    assert netos[("iPhone 18 Pro Max", "256GB", "Black")] == 1420      # 1430 - 10
    assert netos[("Cargador Apple 20W", "", "Todos")] == 18             # excepción: sin descuento
    assert netos[("Cable Apple USB-C a Lightning 1 m", "", "Todos")] == 16
    # usados premium (10) y el iPhone CPO no se cargan (regla del 22/12: ni tester ni CPO)
    assert len(carga.ignorados) == 11




def test_ram_de_samsung_se_completa_si_hay_una_sola_opcion():
    cesar = cargar_lista(_texto("2026-12-21_5-cesar-mieres_01.txt"), 5, "2026-12-21", REGLAS)
    catalogo = []
    for x in leer_lista(_texto("2026-12-21_5-cesar-mieres_01.txt"))[0]:
        res = normalizar(x)
        if res.producto and res.producto.categoria == "samsung" and res.producto.ram:
            catalogo.append(res.producto)
    yoni = cargar_lista(_texto("2026-12-21_2-yoni_01.txt"), 2, "2026-12-21", REGLAS, catalogo)
    claves_cesar = {c.clave for c in cesar.costos}
    s26u = next(c for c in yoni.costos if c.grupo == "Samsung S26 Ultra 256GB")
    assert s26u.clave in claves_cesar


def test_precio_repetido_vale_el_ultimo_con_aviso():
    # Regla del 22/12 (Fiamma): si el precio cambia en el día, vale el último que pasaron.
    carga = cargar_lista(_texto("2026-12-21_5-cesar-mieres_01.txt"), 5, "2026-12-21", REGLAS)
    aviso = next(a for a in carga.avisos if "se tomó el último" in a.texto and "iPhone 18 Pro 256GB Silver" in a.texto)
    assert not aviso.bloquea
    silver = [c for c in carga.costos if c.grupo == "iPhone 18 Pro" and c.variante == "256GB" and c.color == "Silver"]
    assert len(silver) == 1


def test_tramos_de_ganancia():
    may, mino = REGLAS["margen_mayorista"], REGLAS["margen_minorista"]
    assert ganancia(199, may) == 15 and ganancia(200, may) == 20
    assert ganancia(350, may) == 25 and ganancia(1200, may) == 35   # límites: la más alta
    assert ganancia(1425, mino) == 79 and ganancia(2000, mino) == 99


def test_igual_que_juan_el_21_12(tmp_path):
    """Con 3 de los 8 proveedores, ningún precio puede salir más barato que en la lista de Juan,
    y los ejemplos del documento tienen que dar igual."""
    listas = [(2, _texto("2026-12-21_2-yoni_01.txt")), (5, _texto("2026-12-21_5-cesar-mieres_01.txt")),
              (3, _texto("2026-12-21_3-kondor_01_airpods.txt"))]
    carpeta = procesar(date(2026, 12, 21), listas, tmp_path)
    mayorista = (carpeta / "Lista mayorista 2026-12-21.txt").read_text(encoding="utf-8")
    minorista = (carpeta / "Lista minorista 2026-12-21.txt").read_text(encoding="utf-8")
    assert "256GB · U$ 1455 · Black, Burgundy, Silver" in mayorista      # 1420 + 35 (igual que Juan)
    assert "▪️ AirPods Pro 3 · U$ 230" in mayorista                      # 210 + 20
    assert "▪️ AirPods Pro 3 · U$ 240" in minorista                      # 210 + 30
    assert "▪️ Cargador Apple 20W · U$ 38" in minorista                  # 18 + 20 fijo
    assert "open box" not in mayorista.lower()
    assert (carpeta / "reporte.md").exists() and (carpeta / "costos.csv").exists()


def test_coral_varios_formatos():
    from motor.colores import leer_colores
    mac = leer_lista(_texto("2026-12-22_6-coral_01.txt"))[0]
    air = next(normalizar(r) for r in mac if "Air" in r.descripcion)
    assert air.producto.nombre == 'MacBook Air M5 13" 16/512GB'
    reloj = next(normalizar(r) for r in mac if "MJEL4" in r.descripcion)
    cesar = next(normalizar(r) for r in leer_lista(_texto("2026-12-21_5-cesar-mieres_01.txt"))[0] if "MJEL4" in r.descripcion)
    assert reloj.producto.clave == cesar.producto.clave  # mismo código de Apple
    ps5 = leer_lista(_texto("2026-12-22_6-coral_02_ps5.txt"))[0]
    assert ps5[0].precio == 930 and ps5[0].por_cantidad == {5: 920, 10: 910, 20: 900}
    iphones = leer_lista(_texto("2026-12-22_6-coral_03_iphone_a_pedido.txt"))[0]
    glacier = [r for r in iphones if r.precio == 1370][0]
    assert normalizar(glacier).producto.nombre == "iPhone 18 Pro 256GB"
    assert leer_colores(glacier.colores)[0] == ["Glacier"]
    assert leer_colores(iphones[-1].colores)[0] == ["Blue"]
    assert any("a pedido" in a for a in normalizar(iphones[0]).producto.avisos)


def test_ip_ricky():
    from motor.colores import leer_colores
    iphones = leer_lista(_texto("2026-12-22_8-ip-ricky_01.txt"))[0]
    assert len(iphones) == 11
    assert normalizar(iphones[4]).producto.nombre == "iPhone 18 Pro 256GB"
    assert leer_colores(iphones[4].colores)[0] == ["Black", "Glacier"]
    cargadores = leer_lista(_texto("2026-12-22_8-ip-ricky_04_cargadores.txt"))[0]
    assert len(cargadores) == 4 and cargadores[0].precio == 17 and cargadores[0].por_cantidad[100] == 13.5
    assert normalizar(cargadores[0]).producto  # "desde 10": queda pendiente en precios.py (23/12)
    macs = leer_lista(_texto("2026-12-22_8-ip-ricky_07_macbook.txt"))[0]
    air = normalizar(macs[5]).producto
    assert macs[5].precio == 1245 and air.variante == "16/512GB"
    assert "teclado" in (normalizar(macs[1]).pendiente or "") or "ESPAÑOL" in " ".join(macs[1].atributos)
    assert normalizar(macs[0]).producto.nombre == 'MacBook Neo 13" 8/256GB'  # toda Neo es de 8GB (Fiamma, 22/12)
    coral = leer_lista("\n".join(_texto(f) for f in ("2026-12-22_6-coral_01.txt", "2026-12-22_6-coral_02_ps5.txt")))[0]
    assert all("QUEDA" not in r.colores for r in coral)


def test_di_electronics():
    from motor.colores import leer_colores
    cargadores = leer_lista(_texto("2026-12-22_7-di-electronics_01.txt"))[0]
    nombres = [normalizar(r).producto.nombre for r in cargadores]
    assert nombres[:3] == ["Cargador Apple 20W", "Cable Apple USB-C a Lightning 1 m", "Cable Apple USB-C a USB-C 1 m"]
    assert cargadores[0].precio == 20 and cargadores[0].por_cantidad == {10: 19, 20: 18}
    mac = leer_lista(_texto("2026-12-22_7-di-electronics_02.txt"))[0]
    assert normalizar(mac[3]).producto.nombre == 'MacBook Air M5 13" 16/512GB' and leer_colores(mac[3].colores)[0] == ["Silver"]
    assert normalizar(mac[1]).producto.nombre == "Apple Watch Ultra 3 49mm"
    nuevos = leer_lista(_texto("2026-12-22_7-di-electronics_06.txt"))[0]
    pro_max = [r for r in nuevos if r.precio in (1430, 1650)]
    assert [normalizar(r).producto.nombre for r in pro_max] == ["iPhone 18 Pro Max 256GB", "iPhone 18 Pro Max 512GB"]
    assert leer_colores(pro_max[1].colores)[0] == ["Burgundy", "Silver"]


def test_gabriel():
    from motor.colores import leer_colores
    filas = leer_lista(_texto("2026-12-22_4-gabriel_01.txt"))[0]
    por_precio = {r.precio: r for r in filas}
    assert normalizar(por_precio[175]).producto.nombre == "AirPods 5 (estuche inalámbrico)"
    assert por_precio[930].por_cantidad == {5: 920, 10: 910}
    assert normalizar(por_precio[750]).producto.nombre == 'iPad Air M4 11" 128GB'
    assert leer_colores(por_precio[750].colores)[0] == ["Blue", "Space Gray", "Starlight"]
    assert normalizar(por_precio[2670]).producto.nombre == 'MacBook Pro M6 14" 32GB/1TB (teclado español)'
    assert normalizar(por_precio[2380]).producto.nombre == 'MacBook Pro M6 14" 24GB/1TB'
    reloj = normalizar(por_precio[825]).producto
    assert (reloj.nombre, reloj.color) == ("Apple Watch Ultra 4 49mm", "Black")  # sin la malla, como Juan
    assert normalizar(por_precio[1120]).producto.nombre == "Mac Mini M6 16/512GB"  # formato de Juan


def test_desde_10_unidades_queda_pendiente_y_no_se_usa():
    from motor.precios import cargar_lista, comparar
    reglas = cargar_reglas()
    ricky = cargar_lista(_texto("2026-12-22_8-ip-ricky_04_cargadores.txt"), 8, "2026-12-22", reglas)
    di = cargar_lista(_texto("2026-12-22_7-di-electronics_01.txt"), 7, "2026-12-22", reglas)
    filas, _ = comparar({8: ricky.costos, 7: di.costos}, reglas)
    c20 = next(f for f in filas if f.grupo == "Cargador Apple 20W")
    assert c20.mejor == 20 and c20.donde == [7]  # el 17 por 10 unidades no entra
    assert c20.por_cantidad == {}   # regla del 23/12: los precios por cantidad no se usan
    assert any(a.bloquea and "solo trae precio por 10 unidades" in a.texto for a in ricky.avisos)


def test_belgrano():
    from motor.colores import leer_colores
    texto = "\n".join(_texto(f"2026-12-22_1-belgrano_0{i}_{n}.txt") for i, n in
                      [(1, "airpods"), (3, "neo"), (5, "macbook_air"), (7, "iphone"), (8, "ofertas")])
    filas = leer_lista(texto)[0]
    nombres = {(normalizar(r).producto.nombre, r.precio) for r in filas if normalizar(r).producto}
    assert ("AirPods 5", 150) in nombres and ('MacBook Neo 13" 8/256GB (teclado español)', 825) in nombres
    assert ("iPhone 18 Pro Max 1TB", 2080) in nombres and ('MacBook Air M5 15" 16/512GB', 1450) in nombres
    star = next(r for r in filas if r.precio == 1225 and "Star" in r.colores)
    assert leer_colores(star.colores)[0] == ["Starlight"]  # en Mac, "Star" es Starlight
    oferta = [r for r in filas if r.precio == 1665]
    assert any(r.por_cantidad == {5: 1655, 10: 1645} for r in oferta)
    reloj = leer_lista(_texto("2026-12-22_1-belgrano_02_ipad_watch.txt"))[0]
    assert sum(1 for r in reloj if r.precio == 280) == 3  # tres mallas bajo "44mm - u$ 280"


def test_kondor_22_12():
    from motor.colores import leer_colores
    filas = leer_lista(_texto("2026-12-22_3-kondor_01.txt"))[0]
    res = [(normalizar(r), r) for r in filas]
    nombres = {(n.producto.nombre, r.precio) for n, r in res if n.producto}
    assert ("Apple Watch SE 3 40mm", 275) in nombres
    assert ('iPad Air M4 11" 256GB', 895) in nombres
    assert ("Samsung S26 Ultra 512GB", 1170) in nombres
    assert ("Sony PS5 Digital 825GB (astrobot + gran turismo)", 960) in nombres or any(p == 960 for _, p in nombres)
    assert any(n.ignorado and "5ta" in r.descripcion for n, r in res)  # iPad 5ta Gen afuera
    reloj = next(r for n, r in res if r.precio == 400)
    assert leer_colores(reloj.colores)[0] == ["Black", "Dark Bronze", "Light Gold"]


def test_apple_watch_se_agrupa_por_caja_sin_malla():
    cesar = {r.precio: normalizar(r).producto for r in leer_lista(_texto("2026-12-22_5-cesar-mieres_01.txt"))[0]
             if "WATCH" in r.descripcion}
    relojes = [normalizar(r).producto for r in leer_lista(_texto("2026-12-22_5-cesar-mieres_01.txt"))[0]
               if "WATCH 12 46MM" in r.descripcion]
    assert sorted(p.color for p in relojes) == ["Black", "Dark Bronze", "Light Gold", "Space Gray"]
    assert {p.nombre for p in relojes} == {"Apple Watch Series 12 46mm"}
    s10 = [normalizar(r).producto.color for r in leer_lista(_texto("2026-12-22_5-cesar-mieres_01.txt"))[0]
           if "S10 46MM" in r.descripcion]
    assert sorted(s10) == ["Black", "Rose Gold"]


def test_xiaomi_5g_solo_se_une_si_hay_una_version():
    from motor.precios import unificar_5g
    reglas = cargar_reglas()
    cesar = ("▪XIAOMI REDMI NOTE 17 4/128GB *$215*\n▪XIAOMI REDMI NOTE 17 5G 6/128GB *$250*\n"
             "▪XIAOMI REDMI NOTE 17 PRO 5G 8/256GB *$365*\n")
    di = "📲 XIAOMI\n\nNOTE 17 PRO 8/256GB BLACK *360*\n"
    cargas = [cargar_lista(cesar, 5, "2026-12-22", reglas), cargar_lista(di, 7, "2026-12-22", reglas)]
    unificar_5g(cargas)
    grupos = {(c.proveedor, c.grupo) for carga in cargas for c in carga.costos}
    assert (7, "Xiaomi Redmi Note 17 Pro 5G 8/256GB") in grupos  # única versión: se une
    assert (5, "Xiaomi Redmi Note 17 4/128GB") in grupos  # César tiene con y sin 5G: queda aparte


def test_colores_por_modelo_duo_e_iphone_17():
    reglas = cargar_reglas()
    texto = "▪IPHONE 17 256GB ESIM *$950*\nBLACK / BLUE / GREEN / LAVANDER\n\n▪IPHONE DUO 512GB *$2450*\nWHITE / BLACK\n"
    c = cargar_lista(texto, 5, "2026-12-22", reglas)
    colores = {(x.grupo, x.color) for x in c.costos}
    assert ("iPhone 17", "Mist Blue") in colores and ("iPhone 17", "Sage") in colores
    assert ("iPhone Duo", "Night Sky") in colores and ("iPhone Duo", "Star White") in colores


def test_volver_a_procesar_el_dia_suma_los_mensajes(tmp_path):
    reglas = cargar_reglas()
    listas = Path(__file__).parent / "listas"
    c1 = (listas / "2026-12-22_6-coral_01.txt").read_text(encoding="utf-8")
    c2 = (listas / "2026-12-22_6-coral_02_ps5.txt").read_text(encoding="utf-8")
    y = (listas / "2026-12-22_2-yoni_01.txt").read_text(encoding="utf-8")
    dia = date(2026, 12, 22)
    procesar(dia, [(6, c1), (2, y)], tmp_path, reglas)
    antes = (tmp_path / "salidas" / "2026-12-22" / "costos.csv").read_text(encoding="utf-8").count("\\n")
    procesar(dia, [(6, c2)], tmp_path, reglas)  # llega un mensaje nuevo de Coral
    despues = (tmp_path / "salidas" / "2026-12-22" / "costos.csv").read_text(encoding="utf-8")
    assert "Yoni" in despues and "Sony PS5" in despues
    assert despues.count("\\n") >= antes
    entradas = sorted(p.name for p in (tmp_path / "entradas" / "2026-12-22").glob("*.txt"))
    assert entradas == ["2-2.txt", "6-1.txt", "6-3.txt"]
    procesar(dia, [(6, c2)], tmp_path, reglas)  # el mismo mensaje pegado otra vez no se duplica
    assert len(list((tmp_path / "entradas" / "2026-12-22").glob("*.txt"))) == 3


def test_dos_mensajes_del_mismo_proveedor_vale_el_ultimo(tmp_path):
    from motor.precios import leer_estado
    reglas = cargar_reglas()
    procesar(date(2026, 12, 22), [(5, "▪IPHONE 17 256GB ESIM *$950*\nBLACK\n")], tmp_path, reglas)
    procesar(date(2026, 12, 22), [(5, "▪IPHONE 17 256GB ESIM *$940*\nBLACK\n")], tmp_path, reglas)
    assert [(c.color, c.neto) for c in leer_estado(tmp_path)[5]] == [("Black", 940)]


def test_seminuevos_y_caracteres_invisibles():
    reglas = cargar_reglas()
    semi = "*SEMINUEVOS* 📱\n\n*17 PRO 256GB* - USD 960\nDEEP BLUE 92%\n"
    c = cargar_lista(semi, 3, "2026-12-22", reglas)
    assert not c.costos and c.ignorados
    c = cargar_lista("▪IPHONE 13 PRO 128GB SEMINUEVO *$400*\nSILVER\n", 5, "2026-12-22", reglas)
    assert not c.costos
    c = cargar_lista("▪IPHONE 17 256GB ESIM *$950*\n\u2060BLACK\n", 5, "2026-12-22", reglas)
    assert [x.color for x in c.costos] == ["Black"]


def test_mensajes_traidos_de_whatsapp_22_12():
    reglas = cargar_reglas()
    carpeta = Path(__file__).parent / "listas" / "whatsapp-22-12"

    def cargar(nombre, prov):
        return cargar_lista((carpeta / nombre).read_text(encoding="utf-8"), prov, "2026-12-22", reglas)

    reloj = cargar("kondor_watch.txt", 3)  # título con carácter invisible delante
    assert {(c.grupo, c.variante) for c in reloj.costos} >= {("Apple Watch SE 3", "40mm"), ("Apple Watch Ultra 4", "49mm")}
    coral = cargar("coral_titulos_cortos.txt", 6)
    assert ("iPhone 16 Pro", "128GB", "Desert", 750) in {(c.grupo, c.variante, c.color, c.neto) for c in coral.costos}
    assert any(c.grupo == "Samsung S25 Ultra 512GB" and c.color == "Gray" for c in coral.costos)
    joy = cargar("coral_joystick.txt", 6)  # "$75 X1 / $73 X3 / $72 X5": 75 por unidad
    assert {(c.color, c.neto) for c in joy.costos} >= {("Blue", 75), ("Camo", 75)}
    assert all(c.por_cantidad == {} for c in joy.costos)   # el 73 x3 y el 72 x5 no se usan (23/12)
    cargador = cargar("ip_ricky_cargador.txt", 8)
    assert [(c.grupo, c.color, c.neto) for c in cargador.costos] == [("Cargador Apple 20W", "Todos", 13)]
    assert not cargar("kondor_seminuevos.txt", 3).costos


def test_magic_keyboard_de_gabriel_no_es_un_ipad():
    # "MAGIC KEY IPAD PRO 13"" (Gabriel, 22/12) se leía como iPad sin capacidad
    carga = cargar_lista('⌨ MAGIC KEY IPAD PRO 13" Black – USD 420', 4, "2026-12-22", REGLAS)
    assert not [a for a in carga.avisos if a.bloquea]
    (c,) = carga.costos
    assert (c.grupo, c.color, c.neto) == ("Magic Keyboard iPad Pro 13", "Black", 420)


def test_solo_se_frena_el_precio_muy_bajo(tmp_path):
    # Cargador 20W del 22/12: un precio muy alto no se usa nunca (gana el más barato), así que no
    # tiene que bloquear; uno muy bajo sí queda pendiente hasta confirmarlo con el proveedor.
    listas = [(7, "CARGADOR APPLE 20W USB-C ORIGINAL $20"), (5, "CARGADOR APPLE 20W USB-C ORIGINAL $25"),
              (1, "CARGADOR APPLE 20W USB-C ORIGINAL $21"), (8, "CARGADOR APPLE 20W USB-C ORIGINAL $13")]
    carpeta = procesar(date(2026, 12, 22), listas, tmp_path)
    reporte = (carpeta / "reporte.md").read_text(encoding="utf-8")
    assert "13 es muy distinto" in reporte and "25 es muy distinto" not in reporte
    mayorista = (carpeta / "Lista mayorista 2026-12-22.txt").read_text(encoding="utf-8")
    assert "Cargador Apple 20W · U$ 35" in mayorista   # 20 + 15 de ganancia


def test_coral_ipad_titulo_en_cursiva():
    texto = (LISTAS / "whatsapp-22-12" / "coral_ipad_23-12.txt").read_text(encoding="utf-8")
    c = cargar_lista(texto, 6, "2026-12-23", cargar_reglas())
    precios = {(x.grupo, x.variante, x.color): x.publicado for x in c.costos}
    assert len(precios) == 26
    assert precios['iPad A16', "128GB", "Silver"] == 530 and precios['iPad A16', "128GB", "Blue"] == 510
    assert precios["iPad Mini A20 Pro", "128GB", "Midnight"] == 835
    assert precios['iPad Pro M5 11"', "256GB + Cellular", "Silver"] == 1540 and precios['iPad Pro M5 11"', "256GB", "Silver"] == 1240
    # MH364LL/A está en el Air 11 de 256 y en el Air 13 de 128: ninguno de los dos azules entra
    assert ('iPad Air M4 11"', "256GB", "Blue") not in precios and ('iPad Air M4 13"', "128GB", "Blue") not in precios
    pendientes = [a.texto for a in c.avisos if a.bloquea]
    assert len(pendientes) == 2 and all("MH364" in p for p in pendientes)


def test_mensajes_del_23_12_sin_precios_por_cantidad():
    reglas = cargar_reglas()
    carpeta = LISTAS / "whatsapp-23-12"

    def cargar(nombre, prov):
        return cargar_lista((carpeta / nombre).read_text(encoding="utf-8"), prov, "2026-12-23", reglas)

    # Kondor: "Burgundy (x3 U$ 1.430 - x5 U$ 1.425 - x10 U$ 1.420)": vale 1435 (−20) y el paréntesis no son colores
    kondor = cargar("kondor_por_cantidad.txt", 3)
    assert {(c.grupo, c.variante, c.color, c.neto) for c in kondor.costos} == {
        ("iPhone 18 Pro Max", "256GB", "Black", 1415), ("iPhone 18 Pro Max", "256GB", "Burgundy", 1415),
        ("iPhone 18 Pro", "256GB", "Burgundy", 1305), ("iPhone 18 Pro", "512GB", "Burgundy", 1530)}
    assert all(c.por_cantidad == {} for c in kondor.costos) and not kondor.avisos
    # Coral: "Blue (activado)" no entra (igual que open box, hasta que Fiamma diga otra cosa)
    coral = cargar("coral_activado.txt", 6)
    assert {c.color for c in coral.costos} == {"Silver", "Orange"}
    from motor.colores import leer_colores
    assert leer_colores("Lavander-White") == (["Lavender", "White"], [])
