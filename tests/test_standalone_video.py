from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import json
import shutil
import subprocess

import numpy as np
import pandas as pd
import pytest

from fit_overlay.config import (LayoutConfig, ProcessorConfig, StandaloneVideoConfig,
                                VideoConfig, load_processor_config)
from fit_overlay.standalone_video import resolve_interval, render_standalone_video


def test_config_without_media(tmp_path):
    path = tmp_path / 'config.json'
    raw = {'input': {'fit_path': 'a.fit', 'output_dir': 'out'},
           'standalone_video': {'enabled': True, 'start_time': '2024-12-21 09:00'},
           'overlays': []}
    path.write_text(json.dumps(raw))
    config = load_processor_config(path)
    assert config.standalone_video.fps == 30
    assert config.standalone_video.start_time.hour == 0
    assert config.standalone_video.playback_speed == 1
    raw['standalone_video']['enabled'] = False
    path.write_text(json.dumps(raw))
    with pytest.raises(ValueError):
        load_processor_config(path)


@pytest.mark.parametrize('source,zoom,valid', [
    ('gsi_photo', 14, True), ('gsi_photo', 18, True),
    ('gsi_photo', 13, False), ('gsi_photo', 19, False),
    ('osm', 9, True), ('unknown', 18, False),
])
def test_map_tile_config(tmp_path, source, zoom, valid):
    path = tmp_path / 'config.json'
    overlay = dict(id='map', type='map', x=0, y=0, width=320, height=180,
                   tile_source=source, tile_zoom=zoom)
    path.write_text(json.dumps({'input': {'fit_path': 'a.fit', 'output_dir': 'out'},
                                'standalone_video': {'enabled': True}, 'overlays': [overlay]}))
    if valid:
        config = load_processor_config(path).overlays[0]
        assert (config.tile_source, config.tile_zoom) == (source, zoom)
    else:
        with pytest.raises(ValueError, match='tile_(zoom|source)'):
            load_processor_config(path)


@pytest.mark.parametrize('field,value', [('fps', 0), ('fps', float('nan')),
    ('fps', float('inf')), ('fps', True), ('playback_speed', -2),
    ('filename', '../out.mp4'), ('filename', 'out.mov'),
    ('start_time', 'invalid'), ('enabled', 'yes')])
def test_invalid_config(tmp_path, field, value):
    path = tmp_path / 'config.json'
    path.write_text(json.dumps({'input': {'fit_path': 'a.fit', 'output_dir': 'out'},
        'standalone_video': {'enabled': True, field: value}, 'overlays': []}))
    with pytest.raises(ValueError):
        load_processor_config(path)


def test_interval_clipping(caplog):
    index = pd.date_range('2024-12-21T00:00Z', periods=3, freq='s')
    settings = StandaloneVideoConfig(start_time=index[0] - pd.Timedelta(seconds=5),
                                    end_time=index[-1] + pd.Timedelta(seconds=5))
    assert resolve_interval(settings, index) == (index[0], index[-1])
    assert 'clipped' in caplog.text
    assert resolve_interval(StandaloneVideoConfig(), index) == (index[0], index[-1])
    with pytest.raises(ValueError):
        resolve_interval(replace(settings, start_time=index[-1]), index)
    with pytest.raises(ValueError):
        resolve_interval(settings, index[:1])


@pytest.mark.skipif(not shutil.which('ffmpeg'), reason='ffmpeg required')
@pytest.mark.parametrize('transparent', [False, True])
def test_encode_speed_alpha_and_no_source(tmp_path, transparent):
    from fit_overlay.pipeline import OverlayVideoProcessor
    from fit_overlay.frames import FrameMaker

    class Marker(FrameMaker):
        def __init__(self):
            super().__init__(2)
            self.times = []
        def make_frame(self, seconds):
            self.times.append(self.frame_time(seconds))
            return np.full((4, 4, 4), [255, 0, 0, 128], dtype=np.uint8)

    config = ProcessorConfig(mp4_dir=tmp_path/'absent', fit_path=tmp_path/'absent.fit',
        output_dir=tmp_path, overlays=(), layout=LayoutConfig(reference_resolution=(16, 16)),
        videos=VideoConfig(background_color=(0, 0, 255)),
        standalone_video=StandaloneVideoConfig(enabled=True, fps=4, playback_speed=2,
                                               filename='result.mov' if transparent else 'result.mp4'),
        output_mode='transparent_overlay' if transparent else 'composited',
        video_codec='libx264', video_preset='ultrafast')
    data = pd.DataFrame(index=pd.date_range('2024-12-21T00:00Z', periods=5, freq='s'))
    maker = Marker()
    overlays = [SimpleNamespace(frame_maker=maker, config=SimpleNamespace(x=0, y=0))]
    path = render_standalone_video(OverlayVideoProcessor(config), data, overlays)
    info = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_streams',
                                              '-of', 'json', str(path)]))['streams']
    assert len(info) == 1
    assert info[0]['r_frame_rate'] == '4/1'
    assert int(info[0]['nb_frames']) == 8
    assert float(info[0]['duration']) == pytest.approx(2)
    assert [(t-data.index[0]).total_seconds() for t in maker.times] == [0, 1, 2, 3]
    assert maker.fps == 2
    if transparent:
        pixels = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(path),
            '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-'])
        frame = np.frombuffer(pixels, dtype=np.uint8).reshape(16, 16, 4)
        assert frame[10, 10, 3] == 0
        assert frame[0, 0, 3] == 128
    assert not list(tmp_path.glob('*.part*'))


def test_run_does_not_scan_media_or_make_contact_sheet(tmp_path, monkeypatch):
    from fit_overlay.pipeline import OverlayVideoProcessor
    from fit_overlay.config import ContactSheetConfig, TimeOverlayConfig
    import fit_overlay.standalone_video as standalone

    config = ProcessorConfig(mp4_dir=tmp_path/'missing', fit_path=tmp_path/'ride.fit',
        output_dir=tmp_path, overlays=(TimeOverlayConfig(id='clock', type='time', enabled=True,
            x=0, y=0, width=64, height=64, refresh_rate_hz=1),),
        standalone_video=StandaloneVideoConfig(enabled=True),
        contact_sheet=ContactSheetConfig(enabled=True))
    config.fit_path.touch()
    processor = OverlayVideoProcessor(config)
    prepared = SimpleNamespace(data=pd.DataFrame(index=pd.date_range('2024-01-01', periods=2, tz='UTC')),
                               points_of_interest=[], route_features=None)
    monkeypatch.setattr(processor, '_prepare_media_data', lambda: prepared)
    monkeypatch.setattr(processor, '_create_overlay_specs', lambda data: [])
    def unexpected(*args):
        pytest.fail('source media processing must not run')
    monkeypatch.setattr(processor, '_generate_contact_sheet', unexpected)
    called = []
    monkeypatch.setattr(standalone, 'render_standalone_video', lambda *args: called.append(args))
    processor.run()
    assert len(called) == 1


def test_encoder_failure_preserves_existing_output(tmp_path):
    from fit_overlay.pipeline import OverlayVideoProcessor
    destination = tmp_path/'result.mp4'
    destination.write_bytes(b'existing output')
    config = ProcessorConfig(mp4_dir=tmp_path, fit_path=tmp_path/'missing',
        output_dir=tmp_path, overlays=(), layout=LayoutConfig(reference_resolution=(16, 16)),
        standalone_video=StandaloneVideoConfig(enabled=True, filename='result.mp4'),
        ffmpeg_binary=Path('/bin/false'))
    data = pd.DataFrame(index=pd.date_range('2024-01-01', periods=2, freq='s', tz='UTC'))
    with pytest.raises(RuntimeError):
        render_standalone_video(OverlayVideoProcessor(config), data, [])
    assert destination.read_bytes() == b'existing output'
    assert not list(tmp_path.glob('.*.part*'))
