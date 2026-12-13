"""Look for Java servers in running JVMs and near the application."""

import os
from pathlib import Path

import psutil


def _java_directories():
    for process in psutil.process_iter(["name"]):
        if (process.info["name"] or "").lower() not in {"java", "javaw", "java.exe", "javaw.exe"}:
            continue
        try:
            yield Path(process.cwd())
        except (OSError, psutil.Error, ValueError):
            continue


def discover(root: Path, configured: str = "") -> list[Path]:
    """Prioritize the selected server and JVMs. Never crawl an entire drive."""
    results: dict[Path, None] = {}

    def consider(directory: Path):
        try:
            if (directory / "server.properties").is_file():
                results[directory.resolve()] = None
        except (OSError, ValueError):
            pass

    selected = Path(configured).expanduser() if configured else None
    if selected:
        consider(selected)
    for directory in _java_directories():
        consider(directory)
    for base in dict.fromkeys((root, root.parent, selected)):
        if not base:
            continue
        consider(base)
        if base.parent == base:
            continue
        try:
            with os.scandir(base) as items:
                for index, item in enumerate(items):
                    if index >= 250:
                        break
                    if not item.name.startswith(".") and item.is_dir(follow_symlinks=False):
                        consider(Path(item.path))
        except (OSError, ValueError):
            continue
    return list(results)
