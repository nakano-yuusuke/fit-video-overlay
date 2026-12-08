"""Spawn workers receive prepared data, never live renderers or open handles."""
from concurrent.futures import ProcessPoolExecutor, as_completed
import logging
import multiprocessing
import signal
from pathlib import Path
import tempfile

import numpy as np

_worker = None
_overlays = None


def export_assets(overlays, directory):
    from .frames import MatplotlibStripGraphFrameMaker
    from .map_frame import MapStaticFrameMaker
    assets = []
    for i, spec in enumerate(overlays):
        maker = spec.frame_maker
        names = []
        if isinstance(maker, MapStaticFrameMaker):
            names = ['row_directions']
            if maker.viewport_mode == 'route_overview':
                names += ['geometry', 'full_image', 'track_points', 'track_times', 'window_has_position']
        elif isinstance(maker, MatplotlibStripGraphFrameMaker) and maker.viewport_mode == 'overview':
            names = ['_strip', '_full_strip', '_axes_layer', '_strip_start_time',
                     '_strip_end_time', '_pixels_per_second', '_y_range', '_strip_x_min',
                     '_strip_x_max', '_strip_cache_key', 'window_seconds']
        values = {}
        for name in names:
            value = getattr(maker, name)
            if isinstance(value, np.ndarray):
                path = directory / f'{i}_{name}.npy'
                np.save(path, value, allow_pickle=False)
                values[name] = (True, path)
            else:
                values[name] = (False, value)
        assets.append(values)
    return assets


def initialize_worker(config, prepared, routes, assets, time_rules, log_level, cancel_event):
    global _worker, _overlays
    from .pipeline import OverlayVideoProcessor
    from .overlay_factory import OverlayFactory
    logging.basicConfig(level=log_level, format='%(asctime)s %(levelname)s [%(processName)s] %(message)s')
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    _worker = OverlayVideoProcessor(config)
    _worker._cancel_event = cancel_event
    _worker._media_time_offset_rules = time_rules
    _worker.overlay_factory = OverlayFactory(prepared.points_of_interest,
        route_progress_column=config.route_progress.progress_column, route_features=prepared.route_features, route_grade=config.grade.route)
    _worker.overlay_factory._route_cache = routes
    _overlays = _worker._create_overlay_specs(prepared.data)
    for spec, values in zip(_overlays, assets):
        maker = spec.frame_maker
        for name, (mapped, value) in values.items():
            setattr(maker, name, np.load(value, mmap_mode='r', allow_pickle=False) if mapped else value)
        # Cache keys use local DataFrame identities; rebind them to this worker.
        key = getattr(maker, '_strip_cache_key', None)
        if key is not None:
            parts = list(key)
            series_keys = []
            for entry, series in zip(parts[-2], maker.graph_series):
                fields = list(entry)
                fields[9] = id(series.data)
                series_keys.append(tuple(fields))
            parts[-2] = tuple(series_keys)
            maker._strip_cache_key = tuple(parts)


def process_video(path):
    _worker._check_cancelled()
    _worker._process_video(path, _overlays)
    return str(path)


def run_spawn(processor, prepared, overlays, paths, max_workers):
    if not paths:
        return
    # Executor shutdown joins children before Windows removes mapped files.
    with tempfile.TemporaryDirectory(prefix='fit_overlay_shared_') as directory:
        assets = export_assets(overlays, Path(directory))
        errors = []
        context = multiprocessing.get_context('spawn')
        cancel_event = context.Event()
        with ProcessPoolExecutor(max_workers=min(max_workers, len(paths)),
                mp_context=context, initializer=initialize_worker,
                initargs=(processor.config, prepared, processor.overlay_factory._route_cache,
                          assets, processor._load_media_time_offset_rules(),
                          logging.getLogger().getEffectiveLevel(), cancel_event)) as pool:
            futures = {}
            try:
                futures = {pool.submit(process_video, path): path for path in paths}
                for future in as_completed(futures):
                    try:
                        future.result()
                    except Exception as exc:
                        errors.append(f'{futures[future]}: {exc}')
            except BaseException:
                cancel_event.set()
                for future in futures:
                    future.cancel()
                raise
        if errors:
            raise RuntimeError('動画処理に失敗しました: ' + '; '.join(errors))
