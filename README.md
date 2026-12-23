# Todo Apple Price Engine

Motor de listas de precios de Todo Apple CABA. Es un proyecto independiente de la tienda online.

Toma las listas que mandan los proveedores por WhatsApp, tal cual se copian y pegan, y arma:

- **Lista mayorista** (TXT para WhatsApp)
- **Lista minorista** (TXT para WhatsApp y PDF para celular)
- **costos.csv**: uso interno, con el costo de cada proveedor, el mejor costo y dónde comprar
- **reporte.md**: lo que cambió, lo que quedó pendiente de revisión y los avisos

Nada se publica ni se envía solo. Todo queda en una carpeta para revisarlo y aprobarlo a mano.

## Reglas

Las reglas salen del documento "Proceso actual de listas de precios (Todo Apple CABA)", más lo que
confirmaron Fiamma y Juan el 21 y el 22/12:

- **Costo neto:** precio publicado menos el descuento del proveedor (Yoni USD 10, Kondor USD 20), salvo las excepciones de cada uno.
- **Mejor costo:** el costo neto más bajo entre los 8 proveedores. Si hay empate, se muestran todos.
- **Precios de venta:** mayorista y minorista suman al mejor costo una ganancia fija por tramo, sin redondeo. En minorista hay además ganancias fijas por tipo de producto. Los valores están en `config/reglas.json`.
- **Comparación:** solo se comparan productos exactamente iguales (modelo, capacidad, RAM, SIM, teclado, estado y color).
- **No se adivina nada.** Lo que falta o es dudoso queda pendiente y no sale en las listas. Por ejemplo, un cable sin largo, un precio repetido con dos valores o un precio muy distinto al de los demás proveedores.
- **Se ignoran:** "LOC", "ULTIMO", condiciones de venta y garantías. Los usados, open box, tester y CPO no entran (de ningún proveedor).
- **MacBook de 13" con chip M que no dice "Neo":** es una MacBook Air.
- **Samsung sin RAM:** si ese modelo con esa capacidad existe en una sola RAM, se completa sola. Si hay varias opciones, queda pendiente.
- **Proveedor que no manda lista:** quedan sus últimos precios.
- **Mensajes por categoría:** si un proveedor manda un mensaje por categoría, cada mensaje reemplaza solo esa categoría.

## Uso (por ahora, desde la terminal)

```bash
python3 -m motor --fecha 2026-12-21 2=yoni.txt 5=cesar.txt 3=kondor_iphone.txt 3=kondor_airpods.txt
```

Cada archivo es el texto de WhatsApp pegado tal cual, con el número del proveedor adelante:

| N.º | Proveedor |
|---|---|
| 1 | Belgrano |
| 2 | Yoni |
| 3 | Kondor |
| 4 | Gabriel |
| 5 | César |
| 6 | Coral |
| 7 | Di Electronics |
| 8 | IP Ricky |

Los resultados quedan en `datos/salidas/FECHA/`. El historial diario se guarda en `datos/historial/`.

Para generar el PDF hace falta tener Google Chrome instalado.

## Pruebas

```bash
python3 -m pytest
```

Las pruebas usan listas reales de Kondor, César y Yoni, guardadas en `tests/listas/`. Como control, se
corrió el motor con las listas del 21/12 de 3 de los 8 proveedores y se comparó con la lista que
armó Juan ese día. De los 271 renglones que aparecen en las dos, 242 dan exactamente el mismo precio
y ninguno da más barato. Los 29 que dan más caro son productos que algún otro proveedor tenía más baratos.

## Página web privada

`web/app.py` es la página para Juan y Fiamma:

1. Se entra con usuario y contraseña.
2. Se pegan todos los mensajes de WhatsApp juntos en una sola casilla (o, si se prefiere, cada lista en la casilla de su proveedor).
3. Se confirma de quién es cada mensaje. Los contactos ya conocidos vienen elegidos.
4. Se revisan los pendientes y la vista previa.
5. Se aprueba.
6. Se descargan el TXT mayorista, el TXT minorista y el PDF.

Antes de aprobar no se puede descargar. Si se vuelve a procesar el día, hay que aprobar de nuevo. Las
listas pegadas quedan guardadas tal cual en `datos/entradas/`.

### Bandeja de mensajes

`motor/bandeja.py` separa lo pegado en mensajes, con el contacto, la fecha y la hora que agrega WhatsApp
al copiar varios juntos. No interpreta precios. Una entrada futura (por ejemplo, leer WhatsApp en la Mac)
solo tiene que entregar esos mismos mensajes: el motor no cambia.

- El proveedor se reconoce por el contacto (`datos/contactos.json`). Si no se conoce, se pregunta; nunca se adivina.
- Los mensajes de otro día y los que no tienen precios vienen destildados.
- Dentro del día vale el último precio según la hora de WhatsApp, aunque se pegue antes.
- Si un mensaje repite productos que ese proveedor ya mandó hoy y omite otros, se pregunta si es la lista
  completa (lo que falta sale) o una actualización (se suma).

### Traer de WhatsApp en la Mac

`motor/whatsapp_mac.py` lee, solo en modo lectura, la copia de los mensajes que guarda la aplicación WhatsApp
(la de la App Store, vinculada al teléfono de Juan). Trae los mensajes recibidos en los chats elegidos
(`datos/whatsapp_chats.json`) y los pasa por la misma bandeja. No envía nada ni guarda datos de otros chats.

- WhatsApp tiene que estar abierto para que la copia esté al día; la pantalla muestra hasta qué hora llega.
- No lee fotos: avisa si algún proveedor mandó.
- No es una vía oficial. Si WhatsApp cambia el archivo, la página lo avisa y se sigue pegando a mano.

### En la Mac de Juan (cómo se usa hoy)

Se abre con doble clic en **Abrir listas.command**. La primera vez:
- prepara todo,
- la primera vez, la página pide elegir las contraseñas de juan y fiamma (con casilleros y repitiéndolas),
- abre la página en el navegador.

Las listas, el historial y las contraseñas quedan en `Documentos/Todo Apple Listas`, fuera del código.
Cada vez que se procesa o se aprueba un día, la carpeta de datos se copia a
`iCloud Drive/Todo Apple Listas - respaldo` (si iCloud Drive está activado). La copia nunca borra nada.
La página solo se puede abrir desde esa Mac. Para cerrarla, se cierra la ventana de Terminal.

La página no se publica en internet: corre solo en la Mac de Juan (decisión del 21/12).

## Próximas mejoras


