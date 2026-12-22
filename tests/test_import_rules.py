"""engine/ and learning/ must never reach sim/, or the model could see the truth.

Files are parsed, never imported. A module name built at run time cannot be seen this way.
"""

import ast
from collections import deque
from collections.abc import Iterator
from importlib.util import resolve_name
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PROTECTED = ("engine", "learning")
FORBIDDEN = "sim"


def module_name(root: Path, file: Path) -> str:
    parts = file.relative_to(root).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def find_file(root: Path, module: str) -> Path | None:
    """Return the file behind a module in this repo, or None for anything else."""
    base = root.joinpath(*module.split("."))
    for file in (base / "__init__.py", base.parent / f"{base.name}.py"):
        if file.is_file():
            return file
    return None


def dynamic_import(call: ast.Call, package: str, aliases: set[str]) -> str | None:
    """Return the module in import_module("x") or __import__("x"), if it is a literal."""
    func = call.func
    if isinstance(func, ast.Attribute):
        matches = func.attr == "import_module"
    else:
        matches = isinstance(func, ast.Name) and func.id in aliases
    if not matches:
        return None
    keywords = {keyword.arg: keyword.value for keyword in call.keywords}
    name = call.args[0] if call.args else keywords.get("name")
    if not (isinstance(name, ast.Constant) and isinstance(name.value, str)):
        return None
    if not name.value.startswith("."):
        return name.value
    anchor = call.args[1] if len(call.args) > 1 else keywords.get("package")
    if isinstance(anchor, ast.Constant) and isinstance(anchor.value, str):
        package = anchor.value
    return resolve_name(name.value, package)


def imports(root: Path, file: Path) -> Iterator[str]:
    """Yield every module name that a file imports, at any depth in the file."""
    module = module_name(root, file)
    package = module if file.name == "__init__.py" else module.rpartition(".")[0]
    nodes = list(ast.walk(ast.parse(file.read_bytes(), filename=str(file))))
    aliases = {"__import__"} | {
        alias.asname or alias.name
        for node in nodes
        if isinstance(node, ast.ImportFrom) and node.module == "importlib"
        for alias in node.names
        if alias.name == "import_module"
    }
    for node in nodes:
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            source = "." * node.level + (node.module or "")
            base = resolve_name(source, package) if node.level else source
            yield base
            for alias in node.names:
                if alias.name != "*":
                    yield f"{base}.{alias.name}"
                    continue
                # A star import can load any submodule through __all__.
                folder = root.joinpath(*base.split("."))
                yield from (module_name(root, child) for child in sorted(folder.glob("*.py")))
        elif isinstance(node, ast.Call):
            name = dynamic_import(node, package, aliases)
            if name:
                yield name


def forbidden_chains(root: Path) -> list[str]:
    """Return the shortest import chain to sim for each module that imports it."""
    queue: deque[tuple[str, ...]] = deque(
        (module_name(root, file),)
        for package in PROTECTED
        for file in sorted((root / package).rglob("*.py"))
    )
    seen = {chain[0] for chain in queue}
    found: list[str] = []
    while queue:
        chain = queue.popleft()
        file = find_file(root, chain[-1])
        if file is None:
            continue
        names = list(dict.fromkeys(imports(root, file)))
        hit = next((name for name in names if name.split(".")[0] == FORBIDDEN), None)
        if hit:
            found.append(" -> ".join((*chain, hit)))
        for name in names:
            # Importing a.b.c also runs a and a.b.
            parts = name.split(".")
            for end in range(1, len(parts) + 1):
                target = ".".join(parts[:end])
                if parts[0] != FORBIDDEN and target not in seen:
                    seen.add(target)
                    queue.append((*chain, target))
    return found


def write(root: Path, files: dict[str, str]) -> None:
    for package in (*PROTECTED, FORBIDDEN, "experiments"):
        (root / package).mkdir()
        (root / package / "__init__.py").touch()
    for name, source in files.items():
        (root / name).write_text(source, encoding="utf-8")


def test_engine_and_learning_never_reach_sim() -> None:
    for package in (*PROTECTED, FORBIDDEN):
        assert (REPO / package / "__init__.py").is_file(), f"{package}/ is missing"
    chains = forbidden_chains(REPO)
    assert not chains, "forbidden import of sim:\n" + "\n".join(chains)


@pytest.mark.parametrize("package", PROTECTED)
@pytest.mark.parametrize(
    ("source", "target"),
    [
        pytest.param("import sim", "sim", id="import"),
        pytest.param("import sim.world", "sim.world", id="import-submodule"),
        pytest.param("import json, sim as s", "sim", id="import-alias"),
        pytest.param("from sim import world", "sim", id="from"),
        pytest.param("from sim.world import truth", "sim.world", id="from-submodule"),
        pytest.param(
            'import importlib\nimportlib.import_module("sim.world")',
            "sim.world",
            id="import-module",
        ),
        pytest.param(
            'from importlib import import_module as load\nload(name="sim")',
            "sim",
            id="import-module-alias",
        ),
        pytest.param('__import__("sim")', "sim", id="dunder-import"),
        pytest.param("def f():\n    import sim", "sim", id="inside-function"),
    ],
)
def test_catches_each_import_form(tmp_path: Path, package: str, source: str, target: str) -> None:
    write(tmp_path, {f"{package}/model.py": source})
    assert forbidden_chains(tmp_path) == [f"{package}.model -> {target}"]


@pytest.mark.parametrize(
    ("source", "middle"),
    [
        pytest.param("import experiments.run", "experiments.run", id="import"),
        pytest.param("from experiments import run", "experiments.run", id="from"),
        pytest.param("from experiments import *", "experiments.run", id="star"),
    ],
)
def test_reports_indirect_chain(tmp_path: Path, source: str, middle: str) -> None:
    write(tmp_path, {"engine/model.py": source, "experiments/run.py": "import sim.world"})
    assert forbidden_chains(tmp_path) == [f"engine.model -> {middle} -> sim.world"]


def test_follows_parent_packages_and_relative_imports(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            "engine/model.py": "import experiments.metrics",
            "experiments/__init__.py": "from . import run",
            "experiments/metrics.py": "",
            "experiments/run.py": "from .world import truth",
            "experiments/world.py": "import sim",
        },
    )
    assert forbidden_chains(tmp_path) == [
        "engine.model -> experiments -> experiments.run -> experiments.world -> sim"
    ]


def test_import_cycle_ends(tmp_path: Path) -> None:
    write(tmp_path, {"engine/a.py": "import engine.b", "engine/b.py": "import engine.a"})
    assert forbidden_chains(tmp_path) == []


def test_clean_code_passes(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            "engine/model.py": "import json\nfrom experiments import metrics",
            "experiments/metrics.py": "import math",
            # Other packages may use sim, as long as engine and learning do not reach them.
            "experiments/run.py": "import sim",
        },
    )
    assert forbidden_chains(tmp_path) == []


@pytest.mark.parametrize(
    "source",
    ["import simplejson", "from simulator import run", "from engine import sim", '"import sim"'],
)
def test_lookalikes_pass(tmp_path: Path, source: str) -> None:
    write(tmp_path, {"engine/model.py": source})
    assert forbidden_chains(tmp_path) == []
