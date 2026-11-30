import json
from dataclasses import replace
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

from fit_overlay.config import ProcessorConfig, load_processor_config
from fit_overlay.pipeline import OverlaySpec, OverlayVideoProcessor


class Maker:
    fps = 2.5
    data = None

    def __init__(self, alpha=True, fail=False):
        self.has_alpha = alpha
        self.fail = fail
        self.times = []

    def prepare_video(self, *args):
        pass

    def make_frame(self, seconds):
        self.times.append(seconds)
        if self.fail and seconds > 0:
            raise ValueError('render failed')
        color = (int(round(seconds * 100)), 80, 160, 128) if self.has_alpha else (10, 80, 160)
        return np.full((8, 8, len(color)), color, dtype=np.uint8)


def spec(maker):
    return OverlaySpec(SimpleNamespace(id='layer/unsafe', x=2, y=2), maker)


class BackendConfigTest(unittest.TestCase):
    def test_backend_selection(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'config.json'
            base = {'input': {'mp4_dir': '.', 'fit_path': 'a.fit', 'output_dir': 'out'}, 'overlays': []}
            for value in (None, 'fifo', 'temp_files', 'auto', 'windows', []):
                raw = dict(base, processing={} if value is None else {'overlay_backend': value})
                path.write_text(json.dumps(raw))
                if value is None or value in ('fifo', 'temp_files'):
                    self.assertEqual(load_processor_config(path).overlay_backend, value or 'fifo')
                else:
                    with self.assertRaises(ValueError):
                        load_processor_config(path)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
class TemporaryVideoTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.processor = OverlayVideoProcessor(ProcessorConfig(
            mp4_dir=self.root, fit_path=self.root / 'a.fit', output_dir=self.root,
            overlays=(), overlay_backend='temp_files', video_codec='libx264',
            video_preset='ultrafast', ffmpeg_binary=Path(shutil.which('ffmpeg')),
            ffprobe_binary=Path(shutil.which('ffprobe')),
        ))

    def test_lossless_rgb_rgba_and_fractional_rate(self):
        for alpha in (False, True):
            with self.subTest(alpha=alpha):
                maker = Maker(alpha)
                inputs = self.processor._write_overlay_videos([spec(maker)], self.root, .9)
                self.assertEqual(maker.times, [0, .4, .8])
                fmt, channels = ('rgba', 4) if alpha else ('rgb24', 3)
                data = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(inputs[0].path),
                                               '-f', 'rawvideo', '-pix_fmt', fmt, 'pipe:1'])
                frames = np.frombuffer(data, np.uint8).reshape(-1, 8, 8, channels)
                self.assertEqual(len(frames), 3)
                for i, frame in enumerate(frames):
                    np.testing.assert_array_equal(frame, Maker(alpha).make_frame(i / 2.5))

    def test_composition_and_cleanup_on_success_and_failure(self):
        source = self.root / 'source.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=black:s=16x16:r=10:d=0.9',
                        '-f', 'lavfi', '-i', 'sine=frequency=440:duration=0.9',
                        '-c:v', 'libx264', '-c:a', 'aac', '-y', str(source)], check=True)
        for failure in (None, 'render', 'compose'):
            with self.subTest(failure=failure):
                workdirs = []
                real_temp = tempfile.TemporaryDirectory

                def create(**kwargs):
                    folder = real_temp(dir=self.root, **kwargs)
                    workdirs.append(Path(folder.name))
                    return folder

                with patch('fit_overlay.pipeline.tempfile.TemporaryDirectory', side_effect=create), \
                     patch.object(self.processor, '_read_video_shot_time', return_value=pd.Timestamp('2024-01-01', tz='UTC')), \
                     patch('fit_overlay.pipeline.os.mkfifo', side_effect=AssertionError('FIFO used')):
                    if failure == 'compose':
                        with patch.object(self.processor, '_compose_video', side_effect=RuntimeError('compose failed')):
                            with self.assertRaisesRegex(RuntimeError, 'compose failed'):
                                self.processor._process_video_inner(source, [spec(Maker())])
                    elif failure == 'render':
                        with self.assertRaisesRegex(ValueError, 'render failed'):
                            self.processor._process_video_inner(source, [spec(Maker(fail=True))])
                    else:
                        self.processor._process_video_inner(source, [spec(Maker())])
                self.assertTrue(workdirs)
                self.assertTrue(all(not folder.exists() for folder in workdirs))
        import ffmpeg
        info = ffmpeg.probe(str(self.root / 'source_output.mp4'))
        self.assertTrue(any(s['codec_type'] == 'audio' for s in info['streams']))
        video = next(s for s in info['streams'] if s['codec_type'] == 'video')
        self.assertAlmostEqual(float(video['duration']), .9, places=2)

    def test_transparent_composition_preserves_order_timing_and_alpha(self):
        self.processor.config = replace(self.processor.config, output_mode='transparent_overlay')
        first, second = Maker(), Maker(False)
        second.fps = 1
        layers = [spec(first), OverlaySpec(SimpleNamespace(id='top', x=6, y=6), second)]
        inputs = self.processor._write_overlay_videos(layers, self.root, .9)
        self.processor._compose_video(
            self.root / 'unused.mp4', inputs, video_length=.9, video_fps=10,
            layout_scale=1, has_audio=False,
            canvas_geometry=self.processor._video_canvas_geometry(16, 16),
        )
        data = subprocess.check_output(['ffmpeg', '-v', 'error', '-i',
            str(self.root / 'unused_overlay.mov'), '-f', 'rawvideo', '-pix_fmt', 'rgba', 'pipe:1'])
        frames = np.frombuffer(data, np.uint8).reshape(-1, 16, 16, 4)
        self.assertEqual(len(frames), 9)
        self.assertTrue(np.all(frames[:, 0, 0, 3] == 0))
        np.testing.assert_allclose(frames[:, 3, 3, 3], 128, atol=1)
        np.testing.assert_allclose(frames[:, 7, 7], np.tile((10, 80, 160, 255), (9, 1)), atol=2)
        self.assertGreater(int(frames[-1, 3, 3, 0]), int(frames[0, 3, 3, 0]) + 50)

    def test_encoder_failure_reports_stderr(self):
        with patch('fit_overlay.pipeline.ffmpeg.compile', return_value=[
            str(self.processor.config.ffmpeg_binary), '-invalid-overlay-option'
        ]):
            with self.assertRaisesRegex(RuntimeError, '一時動画の生成に失敗'):
                self.processor._write_overlay_videos([spec(Maker())], self.root, .9)
