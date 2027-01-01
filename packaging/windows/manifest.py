"""Generate exact NSIS removal commands, preserving user-created project files."""
from pathlib import Path, PureWindowsPath
import sys


def write_manifest(stage):
    root = stage / "app"
    files = set()
    directories = set()
    for path in root.rglob("*"):
        relative = PureWindowsPath(path.relative_to(stage))
        if path.is_dir():
            directories.add(relative)
        else:
            files.add(relative)
            if path.suffix == ".py":
                cache = relative.parent / "__pycache__"
                directories.add(cache)
                files.add(cache / (path.stem + ".cpython-314.pyc"))

    with (stage / "remove.nsh").open("w", encoding="utf-8-sig") as output:
        for command, paths in (("Delete", files), ("RMDir", directories)):
            for path in sorted(paths, reverse=True):
                escaped = str(path).replace("$", "$$")
                print(f'{command} "$INSTDIR\\{escaped}"', file=output)
        print('RMDir "$INSTDIR\\app"', file=output)


if __name__ == "__main__":
    write_manifest(Path(sys.argv[1]))
