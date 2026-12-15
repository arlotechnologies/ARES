"""Build dist/ARES-Setup-<version>.exe.

    python installer/build.py

Steps: build the interface, copy ARES into a staging folder (outside OneDrive), add uv.exe,
draw the icon, and compile installer/ares.iss with Inno Setup 6.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / "installer"
STAGE = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ARES" / "build-stage"
ISCC_PLACES = (
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
    Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
    Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
)


def run(command: list[str], cwd: Path | None = None) -> None:
    print(">", " ".join(command))
    subprocess.run(command, cwd=cwd, check=True, shell=command[0] in ("npm", "npx"))


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from ares import __version__

    iscc = next((p for p in ISCC_PLACES if p.exists()), None)
    uv = shutil.which("uv")
    if not iscc:
        print("Inno Setup 6 is not installed: winget install -e --id JRSoftware.InnoSetup --scope user")
        return 1
    if not uv:
        print("uv is not installed: https://docs.astral.sh/uv/")
        return 1

    run([sys.executable, str(HERE / "make_icon.py"), str(HERE)])
    shutil.copy(HERE / "ares.ico", ROOT / "apps" / "ui" / "public" / "assets" / "favicon.ico")
    run(["npm", "run", "build"], cwd=ROOT / "apps" / "ui")

    if STAGE.exists():
        shutil.rmtree(STAGE)
    (STAGE / "tools").mkdir(parents=True)
    shutil.copytree(ROOT / "ares", STAGE / "app" / "ares",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy(uv, STAGE / "tools" / "uv.exe")

    run([str(iscc), f"/DStage={STAGE}", f"/DAppVersion={__version__}", "/Q", str(HERE / "ares.iss")])
    out = ROOT / "dist" / f"ARES-Setup-{__version__}.exe"
    print(f"built {out} ({out.stat().st_size / 2**20:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
