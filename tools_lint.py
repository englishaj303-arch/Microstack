"""Minimální offline lint (náhrada flake8/ruff/bandit tam, kde nejsou k dispozici)."""
import ast
import sys
from pathlib import Path

MAXLEN = 100
# Kódy odpovídají banditu (offline náhrada pokrývá jen nejčastější případy)
DANGEROUS_NAMES = {"eval": "B307", "exec": "B102"}
DANGEROUS_ATTR = {
    ("os", "system"): "B605", ("os", "popen"): "B605",
    ("pickle", "load"): "B301", ("pickle", "loads"): "B301", ("marshal", "load"): "B302",
    ("yaml", "load"): "B506", ("tempfile", "mktemp"): "B306",
    ("subprocess", "Popen"): "B603", ("subprocess", "run"): "B603",
    ("subprocess", "call"): "B603", ("subprocess", "check_output"): "B603",
}


_NESTED = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)


def _scope(fn: ast.AST) -> tuple[dict[str, int], set[str], set[str]]:
    """(uložené ve vlastním rozsahu, čtené odtud i z vnořených, global/nonlocal)."""
    stores: dict[str, int] = {}
    loads: set[str] = set()
    shared: set[str] = set()
    inner = []
    todo = list(ast.iter_child_nodes(fn))
    while todo:
        n = todo.pop()
        if isinstance(n, _NESTED):
            inner.append(n)
            continue
        if isinstance(n, (ast.Global, ast.Nonlocal)):
            shared.update(n.names)
        elif isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name):
            loads.add(n.target.id)
        elif isinstance(n, ast.Name):
            if isinstance(n.ctx, ast.Store):
                stores[n.id] = min(n.lineno, stores.get(n.id, n.lineno))
            else:
                loads.add(n.id)
        todo.extend(ast.iter_child_nodes(n))
    for child in inner:     # vnořený rozsah čte z vnějšího jen to, co sám neukládá
        c_stores, c_loads, c_shared = _scope(child)
        loads |= c_loads - (set(c_stores) - c_shared)
    return stores, loads, shared


def check(path: Path) -> list[str]:
    src = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        return [f"{path}:{exc.lineno or 1}: E999 SyntaxError: {exc.msg}"]
    out = []
    for i, line in enumerate(src.splitlines(), 1):
        if len(line) > MAXLEN:
            out.append(f"{path}:{i}: E501 řádek {len(line)} > {MAXLEN}")
        if line != line.rstrip():
            out.append(f"{path}:{i}: W291 mezery na konci řádku")
        if "\t" in line:
            out.append(f"{path}:{i}: W191 tabulátor")
    imported = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                imported[(a.asname or a.name).split(".")[0]] = n.lineno
        elif isinstance(n, ast.ImportFrom):
            for a in n.names:
                imported[a.asname or a.name] = n.lineno
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    attrs_base = {n.value.id for n in ast.walk(tree)
                  if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}
    src_lines = src.splitlines()
    for name, ln in imported.items():
        if "noqa" in src_lines[ln - 1]:
            continue
        if name not in names | attrs_base and name != "annotations":
            out.append(f"{path}:{ln}: F401 nepoužitý import {name}")
    for fn in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
        stores, loads, shared = _scope(fn)
        for v, ln in stores.items():
            if v not in loads | shared and v != "_":
                out.append(f"{path}:{ln}: F841 nepoužitá proměnná {v} ve {fn.name}()")
        for d in fn.args.defaults + fn.args.kw_defaults:
            if isinstance(d, (ast.List, ast.Dict, ast.Set)):
                out.append(f"{path}:{fn.lineno}: B006 měnitelná výchozí hodnota")
    for n in ast.walk(tree):
        if isinstance(n, ast.ExceptHandler) and n.type is None:
            out.append(f"{path}:{n.lineno}: E722 holý except")
        if isinstance(n, ast.Assert) and "tests" not in path.parts:
            out.append(f"{path}:{n.lineno}: B101 assert v produkčním kódu")
        if isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Name) and f.id in DANGEROUS_NAMES:
                out.append(f"{path}:{n.lineno}: {DANGEROUS_NAMES[f.id]} nebezpečné volání {f.id}()")
            if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
                code = DANGEROUS_ATTR.get((f.value.id, f.attr))
                if code:
                    out.append(f"{path}:{n.lineno}: {code} riskantní volání "
                               f"{f.value.id}.{f.attr}()")
            for kw in n.keywords:
                # shell=True i shell=<proměnná> (jen literál False je bezpečný)
                if kw.arg == "shell" and not (isinstance(kw.value, ast.Constant)
                                              and kw.value.value is False):
                    out.append(f"{path}:{n.lineno}: B602 potenciální shell=True")
    return out


if __name__ == "__main__":
    problems = []
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    for p in sorted(root.rglob("*.py")):
        parts = p.relative_to(root).parts[:-1]      # .venv, .git, build… se neprocházejí
        if any(x.startswith(".") or x in ("build", "dist", "venv") for x in parts):
            continue
        if p.name != "tools_lint.py":
            problems += check(p)
    print("\n".join(problems) or "OK – bez nálezů")
    sys.exit(1 if problems else 0)
