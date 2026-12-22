#!/usr/bin/env bash
# Spouštěč pro Linux / macOS:  ./start.sh   (nebo: bash start.sh)
cd "$(dirname "$0")" || exit 1

vhodny() {      # spustí se a je to 3.10+
    "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1
}

PY="${MICROSTACK_PYTHON:-}"
if [ -n "$PY" ]; then
    if ! vhodny "$PY"; then
        echo "MICROSTACK_PYTHON není funkční Python 3.10+. / MICROSTACK_PYTHON is not a working Python 3.10+."
        exit 1
    fi
else
    for cand in python3.13 python3.12 python3.11 python3.10 python3 python; do
        if command -v "$cand" >/dev/null 2>&1 && vhodny "$cand"; then
            PY="$(command -v "$cand")"
            break
        fi
    done
fi
if [ -z "$PY" ]; then
    echo "Python 3.10 nebo novější nebyl nalezen. Nainstalujte ho (https://www.python.org/downloads/)."
    echo "Python 3.10 or newer was not found."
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
    # cestu k logu určuje program sám (Linux, macOS i MICROSTACK_CONFIG_DIR)
    LOG="$(.venv/bin/python -c 'from microstack.userdir import log_path; print(log_path())' 2>/dev/null)"
    echo "Program skončil chybou (kód $KOD). Podrobnosti: ${LOG:-microstack.log}"
    echo "The program failed (code $KOD). Details are in the log file above."
    read -r -p "Stiskněte Enter pro zavření..." _
    exit "$KOD"
fi
exit 0
