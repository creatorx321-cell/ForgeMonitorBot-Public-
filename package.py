"""Build one Windows executable and a clean source template from an allowlist."""

from pathlib import Path
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile

from PySide6.QtGui import QGuiApplication

from modules.appearance import icon


def main():
    root = Path(__file__).resolve().parent
    build = root / "build"
    build.mkdir(exist_ok=True)
    app = QGuiApplication([])
    logo = build / "forge.ico"
    if not icon("logo", size=128).pixmap(256, 256).save(str(logo), "ICO"):
        raise RuntimeError("无法生成程序图标。")
    app.quit()
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed",
        "--name", "ForgeMonitor", "--icon", str(logo), "--specpath", str(build),
        "--distpath", str(root), "--log-level", "WARN", str(root / "desktop.py"),
    ], cwd=root, check=True)
    dist = root / "dist"
    dist.mkdir(exist_ok=True)
    with ZipFile(dist / "ForgeMonitor-Windows.zip", "w", ZIP_DEFLATED) as archive:
        for file in ("ForgeMonitor.exe", "README.md"):
            archive.write(root / file, file)
    with ZipFile(dist / "ForgeMonitor-Source.zip", "w", ZIP_DEFLATED) as archive:
        for file in ("README.md", ".env.example", ".gitignore", "config.example.json",
                     "requirements.txt", "bot.py", "config.py", "desktop.py", "package.py"):
            archive.write(root / file, file)
        for module in ("__init__", "discovery", "appearance", "client", "embeds", "logs", "status"):
            archive.write(root / "modules" / f"{module}.py", f"modules/{module}.py")
        for test in ("client", "config", "desktop", "monitor"):
            archive.write(root / "tests" / f"test_{test}.py", f"tests/test_{test}.py")


if __name__ == "__main__":
    main()
