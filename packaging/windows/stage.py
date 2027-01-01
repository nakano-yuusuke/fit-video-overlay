"""Stage the Windows runtime from a clean, locked uv environment."""
import argparse
from importlib.metadata import distributions
from pathlib import Path
import shutil
import sys
import sysconfig
import tomllib

ROOT = Path(__file__).resolve().parents[2]


def stage(target, ffmpeg):
    if sys.platform != "win32" or sysconfig.get_platform() != "win-amd64" or sys.version_info[:2] != (3, 14):
        raise SystemExit("Build with the project's Windows x64 Python 3.14 environment.")
    base = Path(sys.base_prefix)
    packages = Path(sysconfig.get_path("purelib"))
    target.mkdir(parents=True)
    for name in ("python.exe", "pythonw.exe", "python3.dll", "python314.dll", "LICENSE.txt"):
        shutil.copy2(base / name, target)
    for dll in (packages / "PySide6").glob("*140*.dll"):
        shutil.copy2(dll, target)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo")
    shutil.copytree(base / "DLLs", target / "DLLs", ignore=ignore)
    shutil.copytree(base / "Lib", target / "Lib",
                    ignore=shutil.ignore_patterns("site-packages", "__pycache__", "*.pyc", "test", "idlelib", "ensurepip"))
    shutil.copytree(packages, target / "Lib/site-packages", ignore=ignore)
    # Keep imports local, including when the GUI starts a worker using pythonw.exe.
    (target / "python314._pth").write_text(".\nDLLs\nLib\nLib/site-packages\n", encoding="ascii")
    for name in ("fit2mp4.py", "fit2mp4_gui.py", "fit2csv.py", "LICENSE"):
        shutil.copy2(ROOT / name, target)
    shutil.copytree(ROOT / "fit_overlay", target / "fit_overlay", ignore=ignore)
    (target / "themes").mkdir()
    shutil.copy2(ROOT / "themes/default.json", target / "themes")
    tools = target / "bin"
    tools.mkdir()
    for name in ("ffmpeg.exe", "ffprobe.exe"):
        shutil.copy2(ffmpeg / "bin" / name, tools)
    for name in ("LICENSE", "README.txt"):
        shutil.copy2(ffmpeg / name, tools)
    inventory = sorted(f"{dist.name}=={dist.version}" for dist in distributions(path=[str(packages)]))
    (target / "packages.txt").write_text("\n".join(inventory) + "\n", encoding="utf-8")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    (target.parent / "version.nsh").write_text(f'!define VERSION "{version}"\n', encoding="ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target", type=Path)
    parser.add_argument("ffmpeg", type=Path, help="Extracted Gyan FFmpeg distribution")
    args = parser.parse_args()
    stage(args.target, args.ffmpeg)
