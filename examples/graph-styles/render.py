"""Render the gallery from deterministic ride data and a temporary GPX route."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from PIL import Image

from fit_overlay.config import load_processor_config
from fit_overlay.overlay_factory import OverlayFactory


def main():
    here = Path(__file__).resolve().parent
    t = np.arange(181)
    altitude = 410 + 23 * np.sin(t / 19) + 9 * np.cos(t / 8)
    ride = pd.DataFrame(
        {
            "distance": t * 10.0,
            "altitude": altitude,
            "grade_percent": np.gradient(altitude) * 10,
            "speed": 21 + 4 * np.cos(t / 9),
            "signal": np.floor(2 + 2 * np.sin(t / 18)),
            "margin": 55 * np.sin(t / 22),
            "power": 200 + 65 * np.sin(t / 9),
            "heart_rate": 142 + 23 * np.sin(t / 35),
        },
        index=pd.date_range("2024-01-01", periods=len(t), freq="s", tz="UTC"),
    )
    with TemporaryDirectory() as directory:
        root = Path(directory)
        track = "".join(
            f'<trkpt lat="{35 + i * 0.00009}" lon="139"><ele>{v + 8}</ele></trkpt>'
            for i, v in enumerate(altitude)
        )
        (root / "route.gpx").write_text(
            f'<gpx version="1.1"><trk><trkseg>{track}</trkseg></trk></gpx>'
        )
        settings = json.loads((here / "gallery.json").read_text())
        settings["style_path"] = str((here / settings["style_path"]).resolve())
        (root / "config.json").write_text(json.dumps(settings))
        factory = OverlayFactory()
        for config in load_processor_config(root / "config.json").overlays:
            graph = factory.create(config, ride)
            graph.prepare_video(ride.index[0], 180)
            Image.fromarray(graph.make_frame(120)).save(here / f"{config.id}.png")


if __name__ == "__main__":
    main()
