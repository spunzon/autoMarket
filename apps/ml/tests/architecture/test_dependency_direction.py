"""Dependency direction — enforces the layered architecture.

Allowed dependency flow (left may import right, not the reverse):
    api → decision → models → features → data

If this test fails, you have a circular or reverse dependency. Move the
shared logic into the lower-level layer, or create a shared types module.
"""

import ast
from pathlib import Path

SRC_ROOT = Path(__file__).resolve().parents[2] / "src"

# Layers ordered from lowest (data) to highest (api).
# Each layer may only import from layers with a LOWER index.
LAYERS = ["data", "features", "models", "decision", "api"]

LAYER_INDEX = {name: i for i, name in enumerate(LAYERS)}


def _get_imports(filepath: Path) -> list[str]:
    """Return all `from src.X...` or `import src.X...` module strings."""
    source = filepath.read_text()
    tree = ast.parse(source, filename=str(filepath))
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                modules.append(alias.name)
    return modules


def _layer_of(module: str) -> str | None:
    """Extract the layer name from a module path like 'src.data.collectors.binance'."""
    parts = module.split(".")
    # Handle both 'src.data...' and 'data...' patterns
    for part in parts:
        if part in LAYER_INDEX:
            return part
    return None


class TestDependencyDirection:
    """Verify that imports only flow downward through the layer stack."""

    def test_no_reverse_dependencies(self):
        violations = []
        for layer_name in LAYERS:
            layer_dir = SRC_ROOT / layer_name
            if not layer_dir.exists():
                continue
            layer_idx = LAYER_INDEX[layer_name]
            for py_file in layer_dir.rglob("*.py"):
                if py_file.name == "__init__.py":
                    continue
                for module in _get_imports(py_file):
                    imported_layer = _layer_of(module)
                    if imported_layer is None:
                        continue
                    imported_idx = LAYER_INDEX.get(imported_layer)
                    if imported_idx is None:
                        continue
                    if imported_idx > layer_idx:
                        rel = py_file.relative_to(SRC_ROOT)
                        violations.append(
                            f"{rel} ({layer_name}) imports from '{imported_layer}' — not allowed"
                        )
        assert not violations, "Reverse dependencies found:\n" + "\n".join(violations)


class TestWorkersCanImportAnything:
    """Workers sit outside the main layer stack and can import from any layer.

    This test simply verifies the workers directory exists and contains code.
    """

    def test_workers_dir_exists(self):
        workers = SRC_ROOT / "workers"
        assert workers.exists(), "src/workers/ directory is missing"
