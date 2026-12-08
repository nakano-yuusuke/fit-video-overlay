from dataclasses import replace
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from fit_overlay.frames import GraphSeries, MatplotlibStripGraphFrameMaker


def graph(mode="follow", *, fit=False, gpx=True, **limits):
    index = pd.date_range("2024-01-01", periods=101, freq="s", tz="UTC")
    data = pd.DataFrame(
        {"progress": np.arange(101) * 10.0, "altitude": 99.0}, index=index
    )
    route = GraphSeries(
        "gpx",
        "route_altitude_m",
        "progress",
        1.0,
        1.0,
        (0, 190, 90),
        2,
        "linear",
        "all",
        x_values=np.array([0, 100, 200, 240, 290, 310, 770, 900, 1100]),
        y_values=np.array([2000, 104, 104, 105, 110, 114, 400, 400, 1000]),
        fill={"enabled": True, "type": "gradient", "baseline": "y_min"},
    )
    series = [route] if gpx else []
    if fit:
        series.append(
            replace(
                route,
                source="fit",
                column="altitude",
                data=data,
                x_values=None,
                y_values=None,
                fill={},
            )
        )
    return MatplotlibStripGraphFrameMaker(
        1,
        data,
        "altitude",
        str,
        width=240,
        height=100,
        padding=(10, 10, 10, 10),
        viewport_mode=mode,
        x_column="progress",
        window_seconds=8,
        follow_anchor_ratio=0.25,
        sample_interval_seconds=1,
        graph_series=tuple(series),
        show_value=False,
        **limits,
    )


def test_follow_uses_whole_video_viewport_once():
    maker = graph()
    times = maker.data.index
    maker.prepare_video(times[20], 4)
    # Visible distance is 180..300 m. The right edge crosses a segment at
    # 112 m elevation; the high terrain outside the window must not count.
    assert maker._y_range == pytest.approx((104 - 0.64, 112 + 0.64))
    with patch.object(maker, "_render_strip", side_effect=AssertionError("redraw")):
        maker.make_frame(0)
        maker.make_frame(3)
        maker.prepare_video(times[20], 4)
        assert maker._y_range == pytest.approx((103.36, 112.64))
    maker.prepare_video(times[80], 4)
    assert maker._y_range == (399.0, 401.0)


def test_route_continues_beyond_last_fit_record():
    maker = graph()
    maker.prepare_video(maker.data.index[96], 4)
    # The final viewport reaches 1060 m even though the ride ends at 1000 m.
    assert maker._strip_x_max == pytest.approx(1060)
    assert maker._y_range == pytest.approx((520 - 28.8, 880 + 28.8))


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"fit": True}, (99 - 1.04, 112 + 1.04)),
        ({"gpx": False, "fit": True}, (98, 100)),
        ({"mode": "overview"}, (104 - 151.68, 2000 + 151.68)),
        ({"y_min": 90, "y_max": 130}, (90, 130)),
        ({"y_min": 100}, (100, 112.96)),
        ({"y_max": 120}, (102.72, 120)),
    ],
)
def test_other_ranges(kwargs, expected):
    maker = graph(**kwargs)
    maker.prepare_video(maker.data.index[20], 4)
    assert maker._y_range == pytest.approx(expected)
