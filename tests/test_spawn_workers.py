import json
import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from fit_overlay.config import ProcessorConfig, load_processor_config
from fit_overlay.pipeline import OverlaySpec, OverlayVideoProcessor, PreparedMediaData
from fit_overlay.route_feature_profile import RouteFeatureProfile
from fit_overlay.frames import MatplotlibStripGraphFrameMaker
from fit_overlay.spawn_workers import export_assets, initialize_worker


def worker_identity():
    return os.getpid()


def test_spawn_reuses_worker():
    with ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context('spawn')) as pool:
        ids = [pool.submit(worker_identity).result() for _ in range(3)]
    assert len(set(ids)) == 1
    assert ids[0] != os.getpid()


def test_graph_assets_reused(tmp_path):
    data = pd.DataFrame({'value': [1., 2., 3.]}, index=pd.date_range('2024-01-01', periods=3, freq='s', tz='UTC'))
    def make():
        return MatplotlibStripGraphFrameMaker(1., data, 'value', str,
            width=200, height=100, viewport_mode='overview')
    parent = make()
    parent.warmup()
    assets = export_assets([OverlaySpec(SimpleNamespace(id='graph'), parent)], tmp_path)
    child = make()
    config = ProcessorConfig(mp4_dir=tmp_path, fit_path=tmp_path/'a.fit', output_dir=tmp_path, overlays=())
    prepared = PreparedMediaData(data, (), RouteFeatureProfile.empty('route_progress_m'))
    with patch.object(OverlayVideoProcessor, '_create_overlay_specs', return_value=[OverlaySpec(SimpleNamespace(id='graph'), child)]), patch('signal.signal'):
        initialize_worker(config, prepared, {}, assets, (), 20, multiprocessing.get_context('spawn').Event())
    assert isinstance(child._full_strip, np.memmap)
    with patch.object(child, '_render_strip', side_effect=AssertionError('rendered again')):
        child.prepare_video(data.index[0], 1)
        child.make_frame(0)
        child.prepare_video(data.index[1], 1)
        child.make_frame(0)


@pytest.mark.parametrize('method', ['auto', 'fork', 'spawn', 'invalid'])
def test_start_method_config(tmp_path, method):
    path=tmp_path/'config.json'
    path.write_text(json.dumps({'input':{'mp4_dir':'.','fit_path':'a.fit','output_dir':'out'},
                               'overlays':[], 'processing':{'process_start_method':method}}))
    if method == 'invalid':
        with pytest.raises(ValueError): load_processor_config(path)
    else:
        assert load_processor_config(path).process_start_method == method


def test_cancelled_worker_does_not_start_video(tmp_path):
    from fit_overlay import spawn_workers
    event = multiprocessing.get_context('spawn').Event()
    event.set()
    config = ProcessorConfig(mp4_dir=tmp_path, fit_path=tmp_path/'a.fit', output_dir=tmp_path, overlays=())
    worker = OverlayVideoProcessor(config)
    worker._cancel_event = event
    with patch.object(spawn_workers, '_worker', worker), patch.object(worker, '_process_video') as process:
        with pytest.raises(RuntimeError, match='中断'):
            spawn_workers.process_video(tmp_path/'video.mp4')
        process.assert_not_called()
