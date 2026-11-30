"""Render a FIT time interval without source media."""
from __future__ import annotations

import logging
import math
import os
import subprocess
import tempfile
from pathlib import Path

import ffmpeg
import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


def resolve_interval(settings, index):
    """Intersect the requested interval with corrected FIT timestamps."""
    if len(index) == 0:
        raise ValueError("FITに記録がありません。")
    fit_start, fit_end = index.min(), index.max()
    requested_start = pd.Timestamp(settings.start_time) if settings.start_time else fit_start
    requested_end = pd.Timestamp(settings.end_time) if settings.end_time else fit_end
    start, end = max(requested_start, fit_start), min(requested_end, fit_end)
    if start >= end:
        raise ValueError("指定範囲とFIT記録に動画生成可能な共通区間がありません。")
    if start != requested_start or end != requested_end:
        logger.warning("standalone_interval_clipped requested=%s..%s effective=%s..%s",
                       requested_start, requested_end, start, end)
    return start, end


def render_standalone_video(processor, data, overlays) -> Path:
    config = processor.config
    settings = config.standalone_video
    start, end = resolve_interval(settings, data.index)
    source_duration = (end - start).total_seconds()
    duration = source_duration / settings.playback_speed
    width, height = config.layout.reference_resolution or (3840, 2160)
    transparent = config.output_mode == "transparent_overlay"
    destination = config.output_dir / settings.filename
    temporary = destination.with_name(f".{destination.stem}.{os.getpid()}.part{destination.suffix}")
    canvas = np.empty((height, width, 4), dtype=np.uint8)
    canvas[..., :3] = config.videos.background_color
    canvas[..., 3] = 0 if transparent else 255
    options = (processor._transparent_overlay_output_options() if transparent
               else processor._composited_output_options())
    stream = ffmpeg.input("pipe:0", format="rawvideo", pix_fmt="rgba",
                          s=f"{width}x{height}", r=settings.fps)
    command = ffmpeg.compile(ffmpeg.output(stream, str(temporary), **options),
                             cmd=str(config.ffmpeg_binary), overwrite_output=True)
    frame_count = max(1, math.ceil(duration * settings.fps))
    logger.info("standalone_video start=%s end=%s speed=%s fps=%s frames=%d output=%s",
                start, end, settings.playback_speed, settings.fps, frame_count, destination)
    original_rates = [spec.frame_maker.fps for spec in overlays]
    process = None
    try:
        for spec, rate in zip(overlays, original_rates):
            # FrameMaker quantizes source time using fps; convert the output
            # refresh cadence to FIT seconds so every layer uses the same clock.
            spec.frame_maker.fps = rate / settings.playback_speed
            spec.frame_maker.prepare_video(start, source_duration)
        cache = [None] * len(overlays)
        ticks = [-1] * len(overlays)
        with tempfile.TemporaryFile() as stderr:
            process = subprocess.Popen(command, stdin=subprocess.PIPE,
                                       stdout=subprocess.DEVNULL, stderr=stderr)
            try:
                for frame_index in range(frame_count):
                    output_seconds = frame_index / settings.fps
                    composed = canvas.copy()
                    for i, (spec, rate) in enumerate(zip(overlays, original_rates)):
                        tick = math.floor(output_seconds * rate + 1e-9)
                        if ticks[i] != tick:
                            source_seconds = min(tick / rate * settings.playback_speed,
                                                 source_duration)
                            cache[i] = processor._rgba_frame(spec.frame_maker.make_frame(source_seconds))
                            ticks[i] = tick
                        processor._overlay_rgba_at(composed, cache[i],
                                                   x=max(0, spec.config.x), y=max(0, spec.config.y))
                    process.stdin.write(composed.tobytes())
                process.stdin.close()
                result = process.wait()
            except BrokenPipeError:
                result = process.wait()
                stderr.seek(0)
                raise RuntimeError("動画エンコードに失敗しました: " + stderr.read().decode(errors="replace"))
            if result:
                stderr.seek(0)
                raise RuntimeError("動画エンコードに失敗しました: " + stderr.read().decode(errors="replace"))
        temporary.replace(destination)
        return destination
    finally:
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait()
            if process.stdin is not None and not process.stdin.closed:
                try:
                    process.stdin.close()
                except BrokenPipeError:
                    pass
        temporary.unlink(missing_ok=True)
        for spec, rate in zip(overlays, original_rates):
            spec.frame_maker.fps = rate
