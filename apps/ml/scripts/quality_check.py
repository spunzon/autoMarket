#!/usr/bin/env python3
"""Quality check script — generates a markdown report of repo health.

Usage:
    python scripts/quality_check.py
"""

from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # repo root
ML_SRC = ROOT / "apps" / "ml" / "src"
WEB_SRC = ROOT / "apps" / "web" / "src"
DOCS = ROOT / "docs"
MAX_LINES = 300


def check_file_sizes() -> list[str]:
    """Find Python files exceeding MAX_LINES."""
    violations = []
    for p in ML_SRC.rglob("*.py"):
        if p.name == "__init__.py":
            continue
        lines = len(p.read_text().splitlines())
        if lines > MAX_LINES:
            rel = p.relative_to(ROOT)
            violations.append(f"- `{rel}`: {lines} lines (max {MAX_LINES})")
    return violations


def count_todos() -> list[str]:
    """Inventory TODO/FIXME/HACK/XXX comments."""
    results = []
    for ext, root in [("*.py", ML_SRC), ("*.ts", WEB_SRC), ("*.tsx", WEB_SRC)]:
        for p in root.rglob(ext):
            for i, line in enumerate(p.read_text().splitlines(), 1):
                for tag in ("TODO", "FIXME", "HACK", "XXX"):
                    if tag in line:
                        rel = p.relative_to(ROOT)
                        results.append(f"- `{rel}:{i}` — {line.strip()}")
                        break
    return results


def check_docs_freshness() -> list[str]:
    """Check docs modified date."""
    results = []
    if not DOCS.exists():
        return ["- `docs/` directory not found"]
    now = datetime.now(UTC)
    for p in DOCS.rglob("*.md"):
        mtime = datetime.fromtimestamp(p.stat().st_mtime, tz=UTC)
        age_days = (now - mtime).days
        rel = p.relative_to(ROOT)
        if age_days > 90:
            results.append(f"- `{rel}`: last modified {age_days} days ago")
    return results


def check_architecture_dirs() -> list[str]:
    """Verify ARCHITECTURE.md mentions match actual dirs."""
    arch_file = DOCS / "ARCHITECTURE.md"
    if not arch_file.exists():
        return ["- `docs/ARCHITECTURE.md` not found"]

    content = arch_file.read_text()
    expected_dirs = ["api", "data", "features", "models", "decision", "evaluation", "workers"]
    missing = []
    for d in expected_dirs:
        dir_path = ML_SRC / d
        if not dir_path.exists():
            missing.append(f"- `src/{d}/` referenced in ARCHITECTURE.md but missing")
        if d not in content:
            missing.append(f"- `src/{d}/` exists but not mentioned in ARCHITECTURE.md")
    return missing


def generate_report() -> str:
    """Generate full quality report as markdown."""
    sections = []
    sections.append("# Quality Report")
    sections.append(f"\n**Generated:** {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}\n")

    # File sizes
    oversized = check_file_sizes()
    if oversized:
        sections.append("## Oversized Files\n")
        sections.extend(oversized)
    else:
        sections.append("## File Sizes\n\nAll Python files under 300 lines.")

    # TODOs
    todos = count_todos()
    sections.append(f"\n## TODOs/FIXMEs ({len(todos)} found)\n")
    if todos:
        sections.extend(todos[:20])
        if len(todos) > 20:
            sections.append(f"\n... and {len(todos) - 20} more")
    else:
        sections.append("None found.")

    # Docs freshness
    stale = check_docs_freshness()
    sections.append("\n## Docs Freshness\n")
    if stale:
        sections.extend(stale)
    else:
        sections.append("All docs updated within 90 days.")

    # Architecture check
    arch_issues = check_architecture_dirs()
    sections.append("\n## Architecture Consistency\n")
    if arch_issues:
        sections.extend(arch_issues)
    else:
        sections.append("ARCHITECTURE.md matches actual directory structure.")

    return "\n".join(sections) + "\n"


if __name__ == "__main__":
    report = generate_report()
    print(report)
