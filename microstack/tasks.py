"""Zrušení úloh a hlášení průběhu (bez závislosti na Qt, použitelné z GUI i CLI).

Konvence: progress(done, total, text="") – hodnoty done/total jsou libovolná čísla.
"""
from __future__ import annotations

import threading


class Cancelled(Exception):
    """Úloha byla zrušena uživatelem."""


class CancelToken:
    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def is_set(self) -> bool:
        return self._event.is_set()

    def check(self) -> None:
        if self._event.is_set():
            raise Cancelled


def check(cancel: CancelToken | None) -> None:
    if cancel is not None:
        cancel.check()


def report(progress, done: float, total: float, text: str = "") -> None:
    if progress is not None:
        progress(done, total, text)


def scaled(progress, start: float, span: float):
    """Převede dílčí průběh (done, total) na úsek <start, start+span> z 1.0."""
    if progress is None:
        return None

    def inner(done: float, total: float, text: str = "") -> None:
        progress(start + span * (done / max(total, 1e-12)), 1.0, text)

    return inner
