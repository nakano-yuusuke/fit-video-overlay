"""Run one editor preview or export outside the GUI process."""
import json
import logging

import ffmpeg
import pandas as pd
from PIL import Image
from dataclasses import replace
from pathlib import Path
import sys

from .config import load_processor_config
from .pipeline import OverlayVideoProcessor, VIDEO_SUFFIXES


def progress(message):
    print(json.dumps({"progress": message}), flush=True)


class PreparationStatus(logging.Handler):
    stages = {
        "load_fit_data": "FITを読み込み中",
        "prepare_overlay_data": "走行データを準備中",
        "add_route_progress": "ルート上の位置を計算中",
        "add_grade": "勾配を計算中",
        "add_route_margin": "ルート情報を準備中",
        "build_traffic_signal_profile": "信号機のデータを準備中",
        "add_place_names": "地名を照合中",
        "load_points_of_interest": "地点情報を読み込み中",
        "add_next_poi": "次の地点を計算中",
        "create_overlay_specs": "グラフ・地図を準備中",
    }

    def emit(self, record):
        stage = getattr(record, "step_name", None)
        if stage in self.stages:
            progress(self.stages[stage])
        elif stage == "warmup_overlay":
            progress(f"部品を準備中（{record.step_details['overlay']}）")


def render_layers(config_path, directory):
    """Keep FIT and renderers in the worker while the timeline is scrubbed."""
    processor = OverlayVideoProcessor(load_processor_config(Path(config_path)))
    logger = logging.getLogger(OverlayVideoProcessor.__module__)
    handler = PreparationStatus()
    logger.addHandler(handler)
    try:
        specs = processor._load_overlay_specs()
    finally:
        logger.removeHandler(handler)
    for line in sys.stdin:
        request = json.loads(line)
        path = Path(request["media"])
        try:
            progress("選択フレームを描画中")
            if path.parent.resolve() != processor.config.mp4_dir.resolve():
                raise ValueError("入力フォルダー内の素材を選択してください。")
            if path.suffix.lower() in VIDEO_SUFFIXES:
                info = ffmpeg.probe(str(path), cmd=str(processor.config.ffprobe_binary))
                timestamp = processor._read_video_shot_time(path, info) + pd.Timedelta(seconds=request["seconds"])
            else:
                timestamp = processor._read_image_shot_time(path)
            files = {}
            for index, spec in enumerate(specs):
                spec.frame_maker.prepare_video(timestamp, 1.0)
                frame = processor._rgba_frame(spec.frame_maker.make_frame(0))
                dest = Path(directory) / f"{index}.png"
                Image.fromarray(frame).save(dest)
                files[spec.config.id] = str(dest)
            reply = {"files": files}
        except Exception as exc:
            reply = {"error": str(exc)}
        print(json.dumps(reply), flush=True)


def main(args):
    config_path, mode, media, seconds, destination = args
    path = Path(media)
    config = load_processor_config(Path(config_path))
    if path.parent.resolve() != config.mp4_dir.resolve():
        raise ValueError("入力フォルダー内の素材を選択してください。")
    config = replace(config, output_dir=Path(destination))
    config.output_dir.mkdir(parents=True, exist_ok=True)
    processor = OverlayVideoProcessor(config)
    overlays = processor._load_overlay_specs()
    video = path.suffix.lower() in VIDEO_SUFFIXES
    if mode == "preview":
        result = (processor._write_video_frame_preview(path, overlays, seconds) if video
                  else processor._write_image_frame_preview(path, overlays))
        print(result)
    elif mode == "sample":
        if video:
            processor._process_video(path, overlays)
        else:
            processor._process_image(path, overlays)
    else:
        raise ValueError(mode)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if sys.argv[1] == "layers":
        render_layers(*sys.argv[2:])
    else:
        main(sys.argv[1:])
