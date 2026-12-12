"""Testy spouštění (verze 0.3.0): spouštěče, diagnostika, log."""
import contextlib
import io
import os
import re
import runpy
import sys
import tempfile
from pathlib import Path

import microstack
from microstack import userdir
from microstack.gui import app

ROOT = Path(__file__).resolve().parent.parent


def test_start_bat_is_ascii_crlf_and_runs_gui_module():
    raw = (ROOT / "start.bat").read_bytes()
    raw.decode("ascii")                                  # žádná diakritika (kódová stránka cmd)
    assert raw.count(b"\r\n") == raw.count(b"\n"), "start.bat musí mít konce řádků CRLF"
    text = raw.decode("ascii")
    for needle in ("microstack.gui.app", "hash_zavislosti.py", "requirements.txt",
                   "--no-index --find-links=wheels", "MICROSTACK_PYTHON", ":chyba"):
        assert needle in text, needle
    assert "activate" not in text.lower().replace("deactivate", "")    # bez Activate.ps1


def test_start_bat_verifies_python_instead_of_trusting_exit_codes():
    """Novy Python Install Manager hlasi chybu i pro nenainstalovanou verzi (zapis od uzivatele):
    spoustec proto musi interpret opravdu spustit, precist verzi a po `venv` ověřit výsledek."""
    text = (ROOT / "start.bat").read_bytes().decode("ascii")
    assert ':zkus' in text and "findstr" in text and "LSS 310" in text
    assert '-c "pass"' not in text                       # stary zpusob (jen navratovy kod)
    assert text.count('if not exist ".venv\\Scripts\\python.exe"') == 2
    assert "py install 3.12" in text and "py list" in text
    assert "^<nul" in text                               # nikdy neceka na vstup


def test_start_sh_and_requirements():
    sh = (ROOT / "start.sh").read_text("utf-8")
    assert sh.startswith("#!/usr/bin/env bash") and "microstack.gui.app" in sh
    assert "\r" not in sh
    reqs = (ROOT / "requirements.txt").read_text("utf-8").splitlines()
    names = {re.split(r"[<>=!~ ]", r, maxsplit=1)[0].lower()
             for r in reqs if r and not r.startswith("#")}
    assert {"numpy", "opencv-python-headless", "tifffile", "imagecodecs", "pyside6"} <= names


def test_hash_script_prints_sha256():
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        runpy.run_path(str(ROOT / "hash_zavislosti.py"), run_name="__main__")
    assert re.fullmatch(r"[0-9a-f]{64}", out.getvalue().strip())


def test_version_option_works_without_pyside():
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert app.main(["--version"]) == 0
    assert out.getvalue().strip() == f"MicroStack {microstack.__version__}"


def test_missing_pyside_gives_clear_message_and_code_2():
    # import PySide6 i PySide6.QtWidgets musí selhat (i když je PySide6 nainstalováno)
    saved = {k: v for k, v in sys.modules.items() if k == "PySide6" or k.startswith("PySide6.")}
    for name in list(saved) + ["PySide6", "PySide6.QtWidgets"]:
        sys.modules[name] = None
    try:
        for args in ([], ["--check"]):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = app.main(args)
            assert code == 2 and "PySide6" in out.getvalue()
    finally:
        for name in ("PySide6", "PySide6.QtWidgets"):
            sys.modules.pop(name, None)
        sys.modules.update(saved)


def test_user_dir_override_and_log_writing():
    with tempfile.TemporaryDirectory() as tmp:
        old = os.environ.get("MICROSTACK_CONFIG_DIR")
        os.environ["MICROSTACK_CONFIG_DIR"] = tmp
        try:
            assert userdir.user_dir() == Path(tmp)
            written = userdir.write_log("první chyba")
            assert written == Path(tmp) / "microstack.log"
            userdir.write_log("druhá chyba")
            text = written.read_text("utf-8")
            assert "první chyba" in text and "druhá chyba" in text
            written.write_text("x" * (userdir.LOG_MAX_BYTES + 10), "utf-8")
            userdir.write_log("nový začátek")                      # přeplněný log se začne znovu
            assert written.read_text("utf-8").count("x") == 0
        finally:
            if old is None:
                os.environ.pop("MICROSTACK_CONFIG_DIR", None)
            else:
                os.environ["MICROSTACK_CONFIG_DIR"] = old


def test_log_to_unwritable_place_returns_none():
    with tempfile.TemporaryDirectory() as tmp:
        blocker = Path(tmp) / "soubor"
        blocker.write_text("x")
        assert userdir.write_log("a", blocker / "podslozka" / "log.txt") is None


def test_format_exception_contains_message():
    try:
        raise ValueError("hlášení")
    except ValueError:
        text = userdir.format_exception(*sys.exc_info())
    assert "ValueError" in text and "hlášení" in text
