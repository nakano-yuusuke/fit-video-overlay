from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from fit_overlay.map_frame import MapStaticFrameMaker


def make_map(tmp_path, *, width=160, height=90, **kwargs):
    data = pd.DataFrame({'position_long': [130., 130.0001, 130.1, 130.1, 130.],
                         'position_lat': [33., 33., 33., 33.1, 33.]},
                        index=pd.date_range('2024-12-21T00:00Z', periods=5, freq='s'))
    with patch.object(MapStaticFrameMaker, '_load_icons', return_value={}):
        maker = MapStaticFrameMaker(1, data, Path('unused'), tmp_path,
            width=width, height=height, display_size_m=1000,
            track_margin_m=10000, use_icon=False, **kwargs)
    maker.prepare_video(data.index[0], 4)
    return maker


def fake_render(geometry):
    # Nonzero background makes unexpected padding/empty crops detectable.
    return np.full((geometry.height_px, geometry.width_px, 3), 100, np.uint8)


def test_reuse_recenter_jump_return_and_track(tmp_path):
    maker = make_map(tmp_path, show_track=True)
    with patch.object(maker.renderer, 'render', side_effect=fake_render) as render:
        assert maker.geometry is None
        first = maker.make_frame(0)
        initial_geometry = maker.geometry
        maker.make_frame(1)
        assert render.call_count == 1
        for second in [2, 3, 4]:
            frame = maker.make_frame(second)
            assert frame.shape == first.shape == (90, 160, 3)
            assert np.all(frame[0, 0] == 100)
            assert maker.geometry.pixels_per_meter == initial_geometry.pixels_per_meter
            assert maker.geometry.width_px == 320
            assert maker.geometry.height_px == 180
            # Reproject all history, not only the new bitmap's time window.
            assert len(maker.track_points) == len(maker.data)
            lon, lat = maker.data.iloc[second][['position_long', 'position_lat']]
            expected = maker.geometry.position_to_pixels(lon, lat,
                image_width=320, image_height=180, clip=False)
            assert tuple(maker.track_points[second, 0]) == expected
        assert render.call_count == 4
        assert maker.geometry.center_lon == initial_geometry.center_lon
        # Returning to the old area retains the earlier route segment.
        assert np.any(frame[..., 1] == 255)


def test_buffer_capped_without_changing_scale(tmp_path):
    maker = make_map(tmp_path)
    maker.renderer.max_image_pixels = 20000
    with patch.object(maker.renderer, 'render', side_effect=fake_render):
        maker.make_frame(0)
    assert 160 <= maker.geometry.width_px < 320
    assert maker.geometry.width_px * maker.geometry.height_px <= 20000
    assert maker.geometry.pixels_per_meter == 0.16


def test_viewport_itself_over_limit_fails_before_render(tmp_path):
    maker = make_map(tmp_path)
    maker.renderer.max_image_pixels = 100
    with patch.object(maker.renderer, 'render') as render:
        with pytest.raises(ValueError, match='表示画面自体'):
            maker.make_frame(0)
        render.assert_not_called()


def test_four_k_long_ride_has_bounded_buffer(tmp_path):
    maker = make_map(tmp_path, width=3840, height=2160)
    def render_without_allocation(geometry):
        assert geometry.width_px * geometry.height_px <= maker.renderer.max_image_pixels
        return np.broadcast_to(np.uint8(100), (geometry.height_px, geometry.width_px, 3))
    with patch.object(maker.renderer, 'render', side_effect=render_without_allocation):
        for second in [0, 3]:
            assert maker.make_frame(second).shape == (2160, 3840, 3)
            assert (maker.geometry.width_px, maker.geometry.height_px) == (7680, 4320)


def test_missing_position_and_outside_window_do_not_render(tmp_path):
    maker = make_map(tmp_path)
    maker.data.loc[maker.data.index[2], ['position_long', 'position_lat']] = np.nan
    with patch.object(maker.renderer, 'render', side_effect=fake_render) as render:
        maker.make_frame(2)
        assert render.call_count == 0
        maker.make_frame(3)
        assert render.call_count == 1
        maker.prepare_video(maker.data.index[-1] + pd.Timedelta(seconds=1), 2)
        maker.make_frame(0)
        assert render.call_count == 1


def test_overview_keeps_whole_route_geometry(tmp_path):
    maker = make_map(tmp_path, viewport_mode='route_overview')
    geometry = maker.geometry
    with patch.object(maker.renderer, 'render', side_effect=fake_render) as render:
        maker.warmup()
        for second in [0, 2, 4]:
            assert maker.make_frame(second).shape == (90, 160, 3)
            assert maker.geometry is geometry
        assert render.call_count == 1


def test_renderer_guard_is_still_active(tmp_path):
    maker = make_map(tmp_path)
    with patch.object(maker.renderer, 'render', side_effect=fake_render):
        maker.make_frame(0)
    maker.renderer.max_image_pixels = 1
    with pytest.raises(ValueError, match='静的地図が大きすぎます'):
        maker.renderer.render(maker.geometry)


@pytest.mark.parametrize('unit', ['ns', 'us'])
def test_interpolated_position_uses_index_time_units(tmp_path, unit):
    maker = make_map(tmp_path)
    maker.data.index = maker.data.index.as_unit(unit)
    maker.fps = 2
    with patch.object(maker.renderer, 'render', side_effect=fake_render):
        maker.make_frame(1.5)
    assert maker.geometry.center_lon == pytest.approx((130.0001 + 130.1) / 2)


def test_real_renderer_with_offline_tiles_and_route(tmp_path):
    from PIL import Image
    from types import SimpleNamespace
    maker = make_map(tmp_path, show_track=True, show_route=True, background_alpha=0.5)
    maker.route = SimpleNamespace(longitudes=np.array([130., 130.1, 130.1]),
                                  latitudes=np.array([33., 33., 33.1]))
    def tile_image(tile):
        return Image.new('RGB', (256, 256), (80, 100, 120)), maker.renderer.tiles.tileextent(tile), 'lower'
    # Exercise Cartopy/Matplotlib rendering and re-render without network access.
    maker.renderer.zoom = 8
    with patch.object(maker.renderer.tiles, 'get_image', side_effect=tile_image):
        for second in [0, 3]:
            frame = maker.make_frame(second)
            assert frame.shape == (90, 160, 4)
            assert frame[0, 0, 3] == 128
            assert maker.geometry.center_lon == maker.data.iloc[second].position_long
            assert maker.geometry.center_lat == maker.data.iloc[second].position_lat
