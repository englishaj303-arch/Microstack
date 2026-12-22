"""Spuštění GUI:  python -m microstack.gui.app   (vyžaduje PySide6).

Volby:  --version   vypíše verzi (nepotřebuje PySide6)
        --check     rychlá kontrola prostředí: otevře okno bez zobrazení a vypíše výsledek
Chyby se zapisují do logu (viz microstack.userdir.log_path) a ukážou v dialogu.
"""
from __future__ import annotations

import contextlib
import faulthandler
import os
import sys

from .. import __version__
from ..i18n import get_language, set_language, tr
from ..settings import saved_language
from ..userdir import format_exception, log_path, user_dir, write_log

INSTALL_HINT = ("PySide6 není nainstalováno. Spusťte program přes start.bat (Windows) nebo "
                "start.sh, případně: pip install -r requirements.txt")


USAGE = ("Použití: microstack-gui [--version] [--check] [--help]\n"
         "  --version  vypíše verzi\n"
         "  --check    zkontroluje prostředí (otevře okno bez zobrazení)\n"
         "  --help     vypíše tuto nápovědu")


def _versions() -> str:
    parts = [f"MicroStack {__version__}", f"Python {sys.version.split()[0]}",
             sys.platform]
    for name in ("numpy", "cv2", "tifffile", "PySide6"):
        try:
            module = __import__(name)
            parts.append(f"{name} {getattr(module, '__version__', '?')}")
        except ImportError:
            parts.append(tr("{0} CHYBÍ", name))
    return ", ".join(parts)


def _install_crash_handlers(app=None) -> None:
    # pády na úrovni Qt / C (např. Access Violation) se zapíšou do logu; složka se musí
    # vytvořit předem, jinak by při první instalaci log vůbec nevznikl
    with contextlib.suppress(OSError):
        log_path().parent.mkdir(parents=True, exist_ok=True)
        faulthandler.enable(open(log_path(), "a", encoding="utf-8"))  # noqa: SIM115

    def hook(exc_type, exc, tb) -> None:
        text = format_exception(exc_type, exc, tb)
        written = write_log(f"{_versions()}\n{text}")
        sys.stderr.write(text)
        try:
            from PySide6.QtWidgets import QApplication

            from . import safe
            if QApplication.instance() is not None:
                where = "\n\n" + tr("Podrobnosti jsou v souboru:\n{0}", written) if written else ""
                safe.critical(None, tr("MicroStack – chyba"),
                              f"{exc_type.__name__}: {exc}{where}")
        except Exception as err:  # noqa: BLE001 – hlášení chyby nesmí samo způsobit další pád
            sys.stderr.write(tr("(dialog s chybou se nepodařilo zobrazit: {0})\n",
                                err))

    sys.excepthook = hook


def _translate_qt(app) -> None:
    """Tlačítka Qt (Ano/Ne/Storno…) česky; v angličtině jsou anglická už od Qt."""
    if get_language() != "cs":
        return
    from PySide6.QtCore import QLibraryInfo, QTranslator

    translator = QTranslator(app)
    if translator.load("qtbase_cs",
                       QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)


def check() -> int:
    """Otevře hlavní okno bez zobrazení; vypíše verze a výsledek. 0 = vše v pořádku."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    print(_versions())
    try:
        from PySide6.QtWidgets import QApplication

        from .main_window import MainWindow
        from .theme import apply_theme
    except ImportError as exc:
        print(tr("CHYBA: {0}\n{1}", exc, tr(INSTALL_HINT)))
        return 2
    try:
        app = QApplication(sys.argv[:1])
        apply_theme(app)
        window = MainWindow()
        window.show()
        app.processEvents()
        window.close()
    except Exception:  # noqa: BLE001 – diagnostika má vypsat jakoukoli chybu
        text = format_exception(*sys.exc_info())
        written = write_log(f"--check selhal\n{_versions()}\n{text}")
        print(text)
        print(tr("Chyba je zapsána i do: {0}", written))
        return 1
    print(tr("OK: hlavní okno se otevřelo bez chyby."))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    set_language(saved_language(user_dir() / "settings.json"))
    if "-h" in args or "--help" in args:
        print(tr(USAGE))
        return 0
    if "--version" in args:
        print(f"MicroStack {__version__}")
        return 0
    if "--check" in args:
        return check()
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print(tr(INSTALL_HINT))
        return 2
    from .main_window import MainWindow
    from .theme import apply_theme

    app = QApplication(sys.argv[:1] + args)
    app.setApplicationName("MicroStack")
    _install_crash_handlers(app)
    apply_theme(app)
    window = MainWindow()
    _translate_qt(app)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
