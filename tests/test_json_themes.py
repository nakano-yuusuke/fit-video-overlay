import json

import numpy as np
import pandas as pd
import pytest

from fit_overlay.config import load_processor_config
from fit_overlay.frames import GraphSeries, MatplotlibStripGraphFrameMaker
from fit_overlay.graph_paint import slope_values
from fit_overlay.styles import resolve_config_styles
from fit_overlay.style_assets import snapshot_style_assets


def overlay(kind, **settings):
    return dict(id=kind, type=kind, x=0, y=0, width=200, height=100, **settings)


def config(tmp_path, raw):
    path = tmp_path / "video.json"
    path.write_text(
        json.dumps(
            dict(input=dict(mp4_dir=".", fit_path="test.fit", output_dir="out"), **raw)
        )
    )
    return load_processor_config(path)


def test_namespaces_resources_null_and_snapshot(tmp_path):
    directory = tmp_path / "themes"
    directory.mkdir()
    icon = directory / "pin.png"
    icon.write_bytes(b"old")
    (directory / "theme.json").write_text(
        json.dumps(
            {
                "text": {"font_size": 23},
                "text_overlay": {"label": {"text": {"color": [12, 34, 56]}}},
                "time": {"label": {"text": {"color": [64, 32, 16]}}},
                "map": {
                    "default": {
                        "icon": "pin.png",
                        "directional_icons": {"north": "pin.png"},
                    }
                },
            }
        )
    )
    settings = dict(
        style_path="themes/theme.json",
        styles={"map": {"default": {"directional_icons": None}}},
        overlays=[
            overlay("text", column="name", style="label"),
            overlay("time", style="label"),
            overlay("map", style_overrides={"use_icon": False}),
        ],
    )
    text, clock, map_config = config(tmp_path, settings).overlays
    assert text.text.font_size == clock.text.font_size == 23
    assert text.text.color == (12, 34, 56) and clock.text.color == (64, 32, 16)
    assert map_config.directional_icons is None and map_config.icon == icon
    frozen = snapshot_style_assets(map_config, tmp_path)
    icon.write_bytes(b"new")
    assert frozen.icon.read_bytes() == b"old"
    assert snapshot_style_assets(map_config, directory).icon.read_bytes() == b"new"


def test_series_uses_only_named_series_keys(tmp_path):
    raw = dict(
        styles={
            "graph": {
                "default": {"line": {"width": 2}},
                "route": {"grid": {"enabled": False}, "line": {"color": [1, 2, 3]}},
            }
        },
        overlays=[
            overlay(
                "graph",
                column="power",
                style_overrides={"line": {"width": 1.5}},
                series=[{"style": "route", "column": "power"}],
            )
        ],
    )
    graph = config(tmp_path, raw).overlays[0]
    assert graph.series[0].line_thickness == 1.5
    assert graph.series[0].line_color == (1, 2, 3)
    assert "axes.grid" not in graph.rc_params
    raw["overlays"][0]["series"][0]["style_overrides"] = {"axes": {"width": 1}}
    with pytest.raises(ValueError, match="series.style_overrides"):
        config(tmp_path, raw)


def test_mixed_style_paths(tmp_path):
    (tmp_path / "theme.json").write_text("{}")
    with pytest.raises(ValueError, match="mplstyle"):
        resolve_config_styles(
            {
                "style_path": "theme.json",
                "overlays": [overlay("graph", style_path="old.mplstyle")],
            },
            tmp_path,
        )


def test_mixed_reveal_array_order():
    data = pd.DataFrame(
        {"a": [1.0, 1.0, 1.0]},
        index=pd.date_range("2024-01-01", periods=3, freq="s", tz="UTC"),
    )
    red = GraphSeries(
        "fit",
        "a",
        None,
        1,
        1,
        (255, 0, 0),
        4,
        "linear",
        "all",
        data=data,
        fill={"enabled": True, "alpha": 1, "baseline": 0},
    )
    blue = GraphSeries(
        "fit",
        "a",
        None,
        1,
        1,
        (0, 0, 255),
        4,
        "linear",
        "past",
        data=data,
        fill={"enabled": True, "alpha": 1, "baseline": 0},
    )
    for order, expected in [((red, blue), [0, 0, 255]), ((blue, red), [255, 0, 0])]:
        graph = MatplotlibStripGraphFrameMaker(
            1,
            data,
            "a",
            str,
            width=160,
            height=100,
            padding=(0, 0, 0, 0),
            y_min=0,
            y_max=2,
            show_value=False,
            viewport_mode="overview",
            graph_series=order,
        )
        graph.prepare_video(data.index[0], 2)
        layer = graph._overview_strip_until(data.index[1])
        np.testing.assert_array_equal(layer[75, 30, :3], expected)
        np.testing.assert_array_equal(layer[75, 125, :3], [255, 0, 0])


def test_slopes_never_cross_missing_or_reversed_x():
    x = np.array([0, 1, 2, 3, 2, 3, 4], float)
    y = np.array([0, 2, np.nan, 12, 3, 6, 9])
    result = slope_values(x, y, 2)
    np.testing.assert_allclose(result, [2, 2, np.nan, np.nan, 3, 3, 3], equal_nan=True)


def paint_layer(y, settings, *, color=None, steps=False, limits=(0, 10)):
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from fit_overlay.graph_paint import draw_series

    figure = plt.Figure(figsize=(2, 1), dpi=100)
    figure.patch.set_alpha(0)
    canvas = FigureCanvasAgg(figure)
    ax = figure.add_axes((0, 0, 1, 1))
    ax.set_axis_off()
    ax.set_xlim(0, len(y) - 1)
    ax.set_ylim(*limits)
    series = GraphSeries(
        "fit", "y", None, 1, 1, (0, 255, 0), 1, "linear", "all", fill=settings
    )
    draw_series(
        ax,
        series,
        np.arange(len(y), dtype=float),
        np.array(y, dtype=float),
        color,
        "steps-post" if steps else "default",
        1,
    )
    canvas.draw()
    return np.asarray(canvas.buffer_rgba()).copy()


def test_numeric_baseline_outside_view_and_y_min():
    for baseline, low in [(0, 0.2), ("y_min", 0)]:
        rgba = paint_layer(
            [320, 320],
            {
                "enabled": True,
                "type": "gradient",
                "baseline": baseline,
                "baseline_alpha": 0,
                "peak_alpha": 0.6,
            },
            limits=(100, 300),
        )
        assert rgba[-1, 100, 3] / 255 == pytest.approx(low, abs=0.015)
        assert rgba[0, 100, 3] / 255 == pytest.approx(0.6, abs=0.015)


def test_geometry_gap_and_missing_color_are_independent():
    opts = {
        "enabled": True,
        "alpha": 1,
        "color": [255, 0, 255],
        "color_mode": "column",
        "color_boundaries": [2],
        "colors": [[255, 0, 0], [0, 0, 255]],
        "apply_to_line": True,
    }
    image = paint_layer(
        [8, 8, np.nan, 8, 8], opts, color=np.array([1, np.nan, 0, 3, 3])
    )
    assert image[50, 25, :3].tolist() == [255, 0, 255]
    assert image[50, 95, 3] == 0
    assert image[50, 175, :3].tolist() == [0, 0, 255]


def test_step_fill_and_sign_crossing():
    step = paint_layer([2, 8, 8], {"enabled": True, "alpha": 1}, steps=True)
    assert step[50, 60, 3] == 0 and step[50, 150, 3] == 255
    sign = paint_layer(
        [-8, 8],
        {
            "enabled": True,
            "baseline": 0,
            "alpha": 1,
            "color_mode": "sign",
            "negative_color": [0, 0, 255],
            "positive_color": [255, 0, 0],
        },
        limits=(-10, 10),
    )
    assert sign[60, 28, :3].tolist() == [0, 0, 255]
    assert sign[40, 168, :3].tolist() == [255, 0, 0]


def test_color_gap_and_interpolation():
    from fit_overlay.graph_paint import sample_observations

    t = pd.date_range("2024-01-01", periods=7, freq="s", tz="UTC")
    values = pd.Series([0, 4, 12], index=t[[0, 2, 6]])
    np.testing.assert_allclose(
        sample_observations(values, t, "linear", 2),
        [0, 2, 4, np.nan, np.nan, np.nan, 12],
        equal_nan=True,
    )
    np.testing.assert_allclose(
        sample_observations(values, t, "previous", 2),
        [0, 0, 4, 4, 4, np.nan, 12],
        equal_nan=True,
    )


def test_named_poi_source_and_individual_override(tmp_path):
    from fit_overlay.poi import load_points_of_interest

    (tmp_path / "route.gpx").write_text(
        '<gpx><wpt lat="35" lon="139"><name>PC1</name></wpt>'
        '<trk><trkseg><trkpt lat="35" lon="139"/><trkpt lat="35.1" lon="139"/></trkseg></trk></gpx>'
    )
    settings = dict(
        styles={
            "poi": {
                "default": {"icon_size": [28, 28]},
                "checkpoint": {"icon": "pc.png"},
                "goal": {"icon": "goal.png"},
            }
        },
        overlays=[],
        points_of_interest={
            "sources": [
                {
                    "type": "gpx_wpt",
                    "gpx_path": "route.gpx",
                    "style": "checkpoint",
                    "icon_size": [40, 40],
                }
            ],
            "items": [{"id": "gpx_wpt_1_1", "style": "goal"}],
        },
    )
    points = load_points_of_interest(config(tmp_path, settings).points_of_interest)
    assert len(points) == 1
    assert points[0].icon_path == tmp_path / "goal.png" and points[0].icon_size == (
        40,
        40,
    )


def test_required_null_clear_and_legacy_priority(tmp_path):
    raw = dict(
        styles={"graph": {"default": {"line": {"width": 7}}}},
        overlays=[
            overlay(
                "graph",
                column="x",
                line_thickness=4,
                style_overrides={"line": {"width": 2}},
            )
        ],
    )
    with pytest.warns(FutureWarning, match="takes precedence"):
        assert config(tmp_path, raw).overlays[0].line_thickness == 2
    raw["overlays"][0].update(column=None)
    with pytest.warns(FutureWarning), pytest.raises(ValueError):
        config(tmp_path, raw)


def _spawn_render(graph_config):
    from fit_overlay.overlay_factory import OverlayFactory

    data = pd.DataFrame(
        {"x": [1, 3, 2]},
        index=pd.date_range("2024-01-01", periods=3, freq="s", tz="UTC"),
    )
    frame = OverlayFactory().create(graph_config, data)
    frame.prepare_video(data.index[0], 2)
    return frame.make_frame(1)


def test_spawn_keeps_resolved_theme_between_workers(tmp_path):
    from concurrent.futures import ProcessPoolExecutor
    import multiprocessing
    import matplotlib

    theme_path = tmp_path / "style.json"
    opts = {
        "graph": {
            "default": {
                "line": {"color": [255, 0, 0], "width": 6},
                "fill": {"enabled": True, "alpha": 1},
                "rc_params": {"font.size": 23},
            }
        }
    }
    theme_path.write_text(json.dumps(opts))
    settings = dict(
        style_path="style.json",
        overlays=[
            overlay("graph", column="x", viewport_mode="overview", show_value=False)
        ],
    )
    saved = config(tmp_path, settings).overlays[0]
    original = matplotlib.rcParams["font.size"]
    expected = _spawn_render(saved)
    assert matplotlib.rcParams["font.size"] == original
    opts["graph"]["default"]["line"]["color"] = [0, 0, 255]
    theme_path.write_text(json.dumps(opts))
    with ProcessPoolExecutor(
        1, mp_context=multiprocessing.get_context("spawn")
    ) as pool:
        np.testing.assert_array_equal(
            pool.submit(_spawn_render, saved).result(), expected
        )
    assert not np.array_equal(
        _spawn_render(config(tmp_path, settings).overlays[0]), expected
    )


def test_graph_standalone_video(tmp_path):
    import shutil, subprocess
    from dataclasses import replace
    from fit_overlay.config import StandaloneVideoConfig, LayoutConfig
    from fit_overlay.overlay_factory import OverlayFactory
    from fit_overlay.pipeline import OverlayVideoProcessor, OverlaySpec
    from fit_overlay.standalone_video import render_standalone_video

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg/ffprobe required")
    raw = dict(
        styles={"graph": {"default": {"fill": {"enabled": True, "type": "gradient"}}}},
        overlays=[overlay("graph", column="y", viewport_mode="overview")],
    )
    resolved = replace(
        config(tmp_path, raw),
        output_dir=tmp_path,
        video_codec="libx264",
        output_mode="composited",
        video_preset="ultrafast",
        layout=LayoutConfig(reference_resolution=(200, 100)),
        standalone_video=StandaloneVideoConfig(
            enabled=True, fps=3, filename="graph.mp4"
        ),
    )
    data = pd.DataFrame(
        {"y": [0, 3, 2]},
        index=pd.date_range("2024-01-01", periods=3, freq="s", tz="UTC"),
    )
    graph = resolved.overlays[0]
    path = render_standalone_video(
        OverlayVideoProcessor(resolved),
        data,
        [OverlaySpec(graph, OverlayFactory().create(graph, data))],
    )
    info = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)]
        )
    )
    assert int(info["streams"][0]["nb_frames"]) == 6
