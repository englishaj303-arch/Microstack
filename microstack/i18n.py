"""Jazyk rozhraní (čeština / angličtina).

Zdrojové texty jsou české a zároveň slouží jako klíče slovníku `i18n_en.EN`. Text se překládá
až ve chvíli zobrazení: `tr("Uloženo: {0}", path)`. Konstanty na úrovni modulu proto drží
český text a `tr()` se volá teprve při jejich použití. Jazyk se nastavuje jednou při spuštění.
"""
from __future__ import annotations

from .i18n_en import EN

LANGUAGES = {"cs": "Čeština", "en": "English"}      # názvy jazyků se nepřekládají
_language = "cs"


def set_language(code: str) -> None:
    global _language
    _language = code if code in LANGUAGES else "cs"


def get_language() -> str:
    return _language


def tr(text: str, *args: object) -> str:
    """Přeloží `text` do zvoleného jazyka a doplní hodnoty do {0}, {1}…"""
    if _language == "en":
        text = EN.get(text, text)
    return text.format(*args) if args else text


def variants(text: str) -> tuple[str, ...]:
    """Text ve všech jazycích (pro rozpoznání názvů uložených v jiném jazyce)."""
    return (text, EN.get(text, text))
