"""Build a working folder for one mutmut run on chosen files (package 9, G1).

mutmut 3 reads its settings only from ``[tool.mutmut]`` in ``pyproject.toml`` of the
folder it runs in, and has no command-line flags for them. This writes a folder that links
to the repository and holds its own ``pyproject.toml``: the repository's file with only
``only_mutate`` and ``pytest_add_cli_args_test_selection`` in ``[tool.mutmut]`` replaced.

    python scripts/mutmut_workdir.py <folder> --only app/x.py [...] --tests tests/t.py [...]

Prints the folder. The repository's own files are never changed.
"""

from __future__ import annotations

import argparse
import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# .env is linked, never copied or read here: the app settings load it from the working folder.
LINKED = ("app", "tests", "alembic", "alembic.ini", "scripts", "conftest.py", "venv", ".env")


def _toml_list(values: list[str]) -> str:
    return "[" + ", ".join(json.dumps(v) for v in values) + "]"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("--only", nargs="+", required=True)
    parser.add_argument("--tests", nargs="+", required=True)
    args = parser.parse_args()

    for path in [*args.only, *args.tests]:
        if not (ROOT / path).exists():
            raise SystemExit(f"not found: {path}")

    base = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["tool"]["mutmut"]
    folder = Path(args.folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    for name in LINKED:
        target = ROOT / name
        link = folder / name
        if target.exists() and not link.exists():
            link.symlink_to(target)
    # mutmut runs pytest from its mutants/ copy, so the settings file is linked there too.
    mutants = folder / "mutants"
    mutants.mkdir(exist_ok=True)
    if (ROOT / ".env").exists() and not (mutants / ".env").exists():
        (mutants / ".env").symlink_to(ROOT / ".env")
    lines = [
        "[tool.mutmut]",
        f"source_paths = {_toml_list(base.get('source_paths', ['app']))}",
        f"only_mutate = {_toml_list(args.only)}",
        f"also_copy = {_toml_list(base.get('also_copy', []))}",
        f"pytest_add_cli_args = {_toml_list(base.get('pytest_add_cli_args', []))}",
        f"pytest_add_cli_args_test_selection = {_toml_list(args.tests)}",
    ]
    # Keep every other section (pytest settings above all); replace only [tool.mutmut].
    text = (ROOT / "pyproject.toml").read_text("utf-8")
    start = text.index("[tool.mutmut]")
    nxt = text.find("\n[", start + 1)
    end = len(text) if nxt == -1 else nxt + 1
    out = text[:start] + "\n".join(lines) + "\n\n" + text[end:]
    (folder / "pyproject.toml").write_text(out, encoding="utf-8")
    print(folder)


if __name__ == "__main__":
    main()
