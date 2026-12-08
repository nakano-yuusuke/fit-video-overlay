"""Pin referenced artwork to one generation, including spawned workers."""

from dataclasses import fields, is_dataclass, replace
from pathlib import Path
import hashlib
import shutil


def snapshot_style_assets(config, directory):
    paths = {}

    def snapshot(value, name=""):
        if (
            isinstance(value, Path)
            and name
            in {
                "icon",
                "background",
                "font_path",
                "value_font_path",
                "style_path",
                "north",
                "east",
                "south",
                "west",
            }
            and value.is_file()
        ):
            if value not in paths:
                target = directory / (
                    hashlib.sha256(str(value).encode()).hexdigest() + value.suffix
                )
                shutil.copyfile(value, target)
                paths[value] = target
            return paths[value]
        if isinstance(value, tuple):
            return tuple(snapshot(item) for item in value)
        if is_dataclass(value):
            return replace(
                value,
                **{
                    f.name: snapshot(getattr(value, f.name), f.name)
                    for f in fields(value)
                },
            )
        return value

    return snapshot(config)
