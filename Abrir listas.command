#!/bin/bash
# Abre la página de listas de Todo Apple en esta Mac. Doble clic para usarla.
# Para cerrarla, cerrá esta ventana de Terminal.
set -e
cd "$(dirname "$0")"
DATOS="$HOME/Documents/Todo Apple Listas"
USUARIOS_ARCHIVO="$DATOS/usuarios.txt"
mkdir -p "$DATOS"

if [ ! -d .venv ]; then
  echo "Preparando por única vez (tarda un minuto)..."
  /usr/bin/python3 -m venv .venv
  ./.venv/bin/pip install -q -r requirements.txt
fi

# Las contraseñas se eligen en la página la primera vez (casilleros con puntitos).

if [ ! -f "$DATOS/clave_sesion.txt" ]; then
  ./.venv/bin/python -c "import secrets;print(secrets.token_hex(32))" > "$DATOS/clave_sesion.txt"
  chmod 600 "$DATOS/clave_sesion.txt"
fi

export USUARIOS_ARCHIVO
export SECRET_KEY="$(cat "$DATOS/clave_sesion.txt")"
export DATOS="$DATOS/datos"
export PORT=8765

echo ""
echo "La página está abierta en http://127.0.0.1:$PORT"
echo "Las listas y el historial se guardan en: Documentos/Todo Apple Listas"
echo "Para cerrarla, cerrá esta ventana."
(sleep 2; open "http://127.0.0.1:$PORT") &
exec ./.venv/bin/python -m web.app
