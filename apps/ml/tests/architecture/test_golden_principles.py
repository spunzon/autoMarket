"""Golden principles — architectural invariants enforced on every commit.

These tests act as guardrails. When one fails, the docstring of the failing
test explains *why* the rule exists and *how* to fix it.
"""

import ast
from pathlib import Path

SRC_ROOT = Path(__file__).resolve().parents[2] / "src"
MAX_FILE_LINES = 300


def _python_files(root: Path) -> list[Path]:
    """Return all .py files under *root*, excluding __init__.py."""
    return [p for p in root.rglob("*.py") if p.name != "__init__.py"]


class TestFileSize:
    """No Python file should exceed 300 lines.

    Large files are hard to review and a sign that responsibilities should be
    split. If you hit this limit, extract a helper module.
    """

    def test_no_file_exceeds_max_lines(self):
        violations = []
        for p in _python_files(SRC_ROOT):
            lines = p.read_text().splitlines()
            if len(lines) > MAX_FILE_LINES:
                violations.append(f"{p.relative_to(SRC_ROOT)}: {len(lines)} lines")
        assert not violations, f"Files exceeding {MAX_FILE_LINES} lines:\n" + "\n".join(violations)


class TestNoWildcardImports:
    """Wildcard imports (`from x import *`) obscure where names come from.

    Fix: replace with explicit imports.
    """

    def test_no_star_imports(self):
        violations = []
        for p in _python_files(SRC_ROOT):
            tree = ast.parse(p.read_text(), filename=str(p))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    for alias in node.names:
                        if alias.name == "*":
                            violations.append(f"{p.relative_to(SRC_ROOT)}:{node.lineno}")
        assert not violations, "Wildcard imports found:\n" + "\n".join(violations)


class TestNoDirectSessionInRoutes:
    """Routes must not instantiate SessionLocal directly.

    Use FastAPI's Depends(get_db) instead. Direct session creation bypasses
    the dependency-injection lifecycle and makes testing harder.

    Fix: add `db: Session = Depends(get_db)` to your route signature.
    """

    def test_routes_use_dependency_injection(self):
        routes_dir = SRC_ROOT / "api" / "routes"
        if not routes_dir.exists():
            return
        violations = []
        for p in _python_files(routes_dir):
            source = p.read_text()
            if "SessionLocal()" in source or "SessionLocal (" in source:
                violations.append(str(p.relative_to(SRC_ROOT)))
        assert not violations, "Direct SessionLocal usage in routes:\n" + "\n".join(violations)


class TestCollectorsReturnPydanticModels:
    """Collector functions must return Pydantic models (list[SomeModel]).

    This ensures data is validated at the boundary. If a collector returns
    raw dicts, wrap them in the appropriate schema from src/data/schemas.py.
    """

    def test_collectors_import_schemas(self):
        collectors_dir = SRC_ROOT / "data" / "collectors"
        if not collectors_dir.exists():
            return
        for p in _python_files(collectors_dir):
            source = p.read_text()
            tree = ast.parse(source, filename=str(p))
            # Check that at least one Pydantic model from schemas is imported
            has_schema_import = False
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    module = node.module or ""
                    if "schemas" in module:
                        has_schema_import = True
                        break
            assert has_schema_import, (
                f"{p.relative_to(SRC_ROOT)} does not import from schemas. "
                "Collectors must return Pydantic models for boundary validation."
            )
