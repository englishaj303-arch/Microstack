#!/usr/bin/env bash
# Spouštěč pro Linux / macOS:  ./start.sh   (nebo: bash start.sh)
cd "$(dirname "$0")" || exit 1

PY="${MICROSTACK_PYTHON:-}"
if [ -z "$PY" ]; then
    for cand in python3.13 python3.12 python3.11 python3.10 python3 python; do
        if command -v "$cand" >/dev/null 2>&1; then PY="$(command -v "$cand")"; break; fi
    done
fi
if [ -z "$PY" ]; then
    echo "Python 3.10 nebo novější nebyl nalezen. Nainstalujte ho (https://www.python.org/downloads/)."
    exit 1
fi
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
    echo "Nalezený Python je příliš starý, potřebuji verzi 3.10 nebo novější."
    exit 1
fi

if [ ! -x .venv/bin/python ]; then
    echo "První spuštění: připravuji prostředí..."
    "$PY" -m venv .venv || { echo "Nepodařilo se vytvořit virtuální prostředí."; exit 1; }
fi
# otisk requirements.txt: při změně se knihovny doinstalují automaticky
HASH="$(.venv/bin/python hash_zavislosti.py 2>/dev/null || echo neznamy)"
if [ ! -f .venv/.nainstalovano ] || [ "$(cat .venv/.nainstalovano)" != "$HASH" ]; then
    echo "Instaluji nebo aktualizuji potřebné knihovny (je potřeba internet)..."
    if [ -d wheels ]; then
        .venv/bin/python -m pip install --no-index --find-links=wheels -r requirements.txt || exit 1
    else
        .venv/bin/python -m pip install -r requirements.txt || exit 1
    fi
    echo "$HASH" > .venv/.nainstalovano || exit 1
fi

.venv/bin/python -m microstack.gui.app "$@"
KOD=$?
if [ "$KOD" -ne 0 ]; then
    echo
    echo "Program skončil chybou (kód $KOD). Podrobnosti: ~/.config/MicroStack/microstack.log"
    read -r -p "Stiskněte Enter pro zavření..." _
    exit "$KOD"
fi
exit 0
