# FIT Video Overlay

English | [日本語](#日本語)

Render FIT activity data, GPX routes, OpenStreetMap maps, graphs, and OSM-derived features as overlays on videos and still images.

## Features

- Config-driven overlay layout for MP4 videos and JPEG/PNG still images.
- Numeric overlays from any numeric FIT-derived column.
- Graph overlays from FIT columns or preprocessed feature columns.
- OpenStreetMap overlays for current-position views and full-route overview views.
- Optional GPX-based route features, such as route progress, route margin, and route-aligned OSM feature counts.
- Boundary-based place-name lookup from a local OSM `.osm.pbf` extract.
- Cached OSM tiles, Overpass feature responses, and local OSM feature indexes for repeatable processing.
- Pillow-based text rendering with optional TrueType fonts.
- Chronological contact sheets and JSON metadata spanning videos and still images.

## Requirements and reproducible environment

The uv environment is based on the working Conda Python **3.14.0** environment.
`.python-version` selects 3.14.0, `pyproject.toml` supports Python 3.14.x and pins
runtime dependencies, and `uv.lock` fixes the complete resolved dependency graph.
Install [uv](https://docs.astral.sh/uv/getting-started/installation/) first, then:

```bash
uv sync --locked
uv run --locked python fit2mp4.py --config overlay_config.json
uv run --locked python -m pytest -q
```

uv creates a project `.venv`. To preserve an existing `.venv`, choose a different
location before syncing (`UV_PROJECT_ENVIRONMENT=/path/to/new/environment` on
Linux, or `$env:UV_PROJECT_ENVIRONMENT = "C:/path/to/new/environment"` in PowerShell).
Development dependencies include pytest; `uv sync --locked --no-dev` installs
only runtime dependencies. Do not copy virtual environments between operating systems.

Most direct and transitive package versions match the baseline environment.
The exception is OpenCV: Conda OpenCV 4.12.0 has been replaced with PyPI
`opencv-python==4.13.0.92`. PyPI 4.12.0.88 requires NumPy below 2.3, conflicting
with the working NumPy 2.3.4. Only one OpenCV distribution is installed.
`tzdata` is explicit so timezone data is available on Windows.

FFmpeg/FFprobe, fonts, GPU drivers and OS libraries are not managed by uv.
Configure their paths for the target machine. Cartopy 0.25.0 has no CPython 3.14
wheel in the locked release, so it builds from source and requires a suitable
C++ build toolchain (including Windows C++ Build Tools on Windows). Windows
installation and native execution have not yet been verified. Linux validation
used a fresh uv virtual environment with the existing Conda Python interpreter.

`requirements.txt` is a generated compatibility export, not the source of truth.
After intentional dependency updates, regenerate it with:

```bash
uv lock
uv export --locked --no-dev --no-hashes --no-emit-project --output-file requirements.txt
```

## Usage

Copy the example config and edit paths for your environment:

```bash
cp overlay_config.example.json overlay_config.json
```

Run:

```bash
python fit2mp4.py --config overlay_config.json
```

Generate a quick layout preview without reading FIT data, rendering real maps, or
encoding video:

```bash
python fit2mp4.py --config overlay_config.json --preview-layout
```

By default, the preview is written to
`input.output_dir/overlay_layout_preview.png`. Use `--preview-output` to choose a
different path.

Generate only chronological contact sheets and their FIT-derived JSON metadata:

```bash
python fit2mp4.py --config overlay_config.json --contact-sheet-only
```

This command takes precedence over `contact_sheet.enabled`. During a normal run,
contact sheets are added only when `contact_sheet.enabled` is `true`.

You can also run without JSON to use the built-in default layout:

```bash
python fit2mp4.py /path/to/media_dir /path/to/activity.fit /path/to/output_dir
```

## Spawn workers / spawn方式の並列処理

`processing.process_start_method` accepts `auto` (default), `fork`, or `spawn`.
With `max_parallel_videos` greater than one, `spawn` starts reusable workers.
The parent prepares corrected FIT data, route features, POIs, overview maps and
overview graphs. Workers build local renderers and process individual videos.
Prepared overview images are stored in temporary `.npy` files and opened read-only
with memory mapping. FIT and route data are copied once per worker. Temporary
shared assets are removed after workers exit. Follow maps and follow graphs remain
video-specific. Ordinary video failures are collected and reported after the jobs
finish. Interrupts cancel queued jobs and request cooperative cancellation of active
jobs; a long preprocessing/rendering operation may delay shutdown.

```json
"processing": {
    "process_start_method": "spawn",
    "overlay_backend": "temp_files",
    "max_parallel_videos": 2
}
```

省略時はLinuxでは従来の`fork`、その他のOSでは`spawn`を選択します。
並列数1以下では従来どおり親で直列処理します。転送方式とは独立した設定なので、
Windowsでは`overlay_backend: "temp_files"`を明示してください。
FFmpeg/FFprobe、入力ファイル、フォントなどのパスも実行環境に合わせる必要があります。
Linuxでspawn経路を検証していますが、Windows実機での動作と実行ファイル配布は未検証です。
静止画・プレビュー・カメラ映像なしの生成は既存経路を使用します。

## Overlay transfer backend / オーバーレイの受け渡し方式

`processing.overlay_backend` selects `fifo` (default, existing POSIX FIFO
streaming) or `temp_files` (lossless intermediate MOV files). For example:

```json
"processing": {
    "overlay_backend": "temp_files",
    "max_parallel_videos": 1
}
```

`temp_files` renders each enabled overlay sequentially to a QuickTime Animation
(`qtrle`) MOV at its own refresh rate, preserving RGB/RGBA pixels. FFmpeg then
composites these files in JSON order using the existing positioning and scaling.
Both composited and transparent outputs are supported; final duration is limited
to the source video duration. Intermediate files use the OS temporary directory
and are deleted after success or an exception. Force-killing the application or
power loss can leave temporary files behind. Allow sufficient temporary disk
space: lossless overlays can be large, and parallel videos each need their own
working space. The FFmpeg build must include the `qtrle` encoder.

一時動画方式は `processing.overlay_backend: "temp_files"` で有効にします。
省略時は従来の `fifo` です。`auto` は未対応です。一時動画は各overlayの
更新頻度・透過を維持し、JSON順に合成します。成功時・例外発生時に一時ファイルを
削除しますが、強制終了時には残る場合があります。OSの一時領域に十分な空き容量が
必要です。この設定は元動画へのオーバーレイ生成にのみ適用され、静止画・プレビュー・
カメラ映像なしの動画生成には影響しません。

This removes the FIFO dependency for this path only. Parallel processing can use `spawn`; native Windows support is not yet verified. Use
`max_parallel_videos: 1` when testing portability and configure the FFmpeg/FFprobe
executable paths for the target environment. This option alone does not establish
Windows support for the whole application.

## Video generation without camera footage

Follow maps (`viewport_mode: "follow"`) keep one local bitmap, normally twice
the viewport width and height. Before a frame would leave that bitmap, the map
is regenerated around the sampled position at the same scale. Buffer dimensions
shrink automatically to respect the existing pixel limit; a viewport exceeding
that limit still fails. `track_margin_m` only controls overview bounds, not the
follow buffer. Old bitmaps are released and disk tile caching is reused. Track
history, route lines and POIs are redrawn in the new local coordinates. This also
applies to camera-video overlays and handles large position jumps during fast
playback. `route_overview` keeps its existing full-route behavior.

`follow` 地図は現在地周辺の画像を保持し、表示範囲が収まらなくなると同じ縮尺で
作り直します。画像は通常、表示画面の縦横それぞれ2倍で、既存のサイズ上限内に
収めます。走行軌跡・予定コース・POIは切り替え先でも表示します。
この動作に追加のJSON設定は不要です。

Set `standalone_video.enabled` to `true` in a separate config and run the usual
`python fit2mp4.py --config <config.json>` command. No `input.mp4_dir` is required.
Existing overlays are drawn in JSON order on `videos.background_color`, at
`layout.reference_resolution` (3840 × 2160 when omitted). For a full-screen map,
place a `map` overlay first at `(0, 0)` with the canvas width and height and
`viewport_mode: "follow"`. Use `encoding.output_mode: "transparent_overlay"` and
a `.mov` filename for transparent QuickTime Animation output; composited output
uses `.mp4` and the existing encoder settings. There is no audio.

```json
"standalone_video": {
    "enabled": true,
    "fps": 30,
    "filename": "fit_replay.mp4",
    "start_time": "2024-12-21 22:54:23",
    "end_time": null,
    "playback_speed": 60
}
```

`fps` defaults to 30, `playback_speed` to 1, and `filename` to `fit_replay.mp4`
(`fit_replay.mov` in transparent mode). A filename must not contain directories.
Files are written below `input.output_dir`; an existing output is replaced only
after successful encoding. Start/end timestamps without a timezone are Japanese
time (Asia/Tokyo); explicit UTC offsets are also accepted. Omitted or null bounds
use the complete FIT recording, **after FIT timestamp corrections**. This mode
ignores `processing.max_fit_duration_minutes` so its default 60-minute limit does
not truncate the ride. Requested bounds are intersected with the FIT range and
clipping is logged. An empty or zero-duration intersection is an error. Output
duration is the selected FIT duration divided by playback speed, rounded up to a
whole output frame. Frames sample the interval from its start, excluding its end.

Overlay `refresh_rate_hz` remains the update rate per **output** second. Each
layer samples FIT time at that cadence multiplied by playback speed. Existing
interpolation and missing-data behavior is preserved. Media time offsets,
contact sheets, and source-media still exports do not run in this mode.
Camera overlap and DNF times are not inferred; select bounds in the dedicated
JSON. Route-margin and next-PC overlays can be disabled for post-DNF walking.

カメラ映像なしで生成する場合は、専用JSONで `standalone_video.enabled` を
`true` にします。開始・終了時刻は省略するとFIT全体、時差のない日時指定は
日本時間として扱います。FIT記録範囲外は切り詰め、重なりがなければエラーに
なります。`fps` は完成動画のFPS、`playback_speed` は再生倍率です。
背景色・解像度・出力フォルダー・各オーバーレイは既存の設定を使います。
このモードでは音声・コンタクトシート・元動画からの静止画書き出しは生成しません。

航空写真で現在地に追従する全画面背景の設定例です。`overlays` の先頭に置くと、
この地図の上にグラフや小窓地図を重ねられます。

```json
{
    "id": "map_background",
    "type": "map",
    "x": 0, "y": 0,
    "width": 3840, "height": 2160,
    "viewport_mode": "follow",
    "display_size_m": 3000,
    "tile_source": "gsi_photo",
    "tile_zoom": 17,
    "background": {"alpha": 1.0},
    "show_track": true
}
```

## Configuration Notes

- `overlay_config.json` is intentionally ignored by Git because it usually contains local paths.
- Use `overlay_config.example.json` as the public template.
- `cache/tiles` stores OSM and GSI raster tiles.
- `cache/osm_features` stores Overpass responses and local OSM-derived indexes such as traffic-signal positions and place-name boundaries.
- `.fit`, `.gpx`, video files, and still images are ignored by default because they are often large or private.

## Configuration Reference

Top-level sections:

| Key | Description |
| --- | --- |
| `input.mp4_dir` | Directory containing source MP4, JPEG, and PNG files. |
| `input.fit_path` | FIT activity file used as the data source. |
| `input.output_dir` | Directory where generated overlays and final media are written. |
| `processing.default_refresh_rate_hz` | Default overlay refresh rate when an overlay does not specify one. |
| `processing.fit_time_offset_seconds` | Time offset applied to FIT timestamps for camera synchronization. |
| `processing.fit_time_offsets` | Optional stepped offsets applied to raw FIT timestamps. Each item has a timezone-aware ISO 8601 `from` value and an absolute `offset_seconds` value. |
| `processing.fit_timestamp_correlation.enabled` | Opt in to mapping FIT record timestamps to the device's internal clock using `timestamp_correlation`. Defaults to `false`. |
| `processing.media_time_offsets` | Optional stepped offsets applied to video metadata times. Each item has `from` and `offset_seconds`; still image inputs are not affected. |
| `processing.max_fit_duration_minutes` | Optional maximum FIT duration to load; `null` loads the full FIT. |
| `processing.max_parallel_videos` | Maximum number of videos processed concurrently. Parallel video processing requires Linux or WSL2. |
| `still_exports` | Optional still-frame exports from videos. Set `enabled`, `positions`, and/or `interval_seconds`. |
| `contact_sheet` | Optional chronological source-media contact sheets and JSON. Relative `output_dir` values are resolved below `input.output_dir`. |
| `layout.reference_resolution` | Reference media size for overlay layout coordinates, e.g. `[3840, 2160]`. |
| `layout.scale_mode` | Layout scaling mode. `fit` scales overlays uniformly to each input media file's resolution. |
| `videos.resize_mode` | `original` preserves the source size; `contain` fits the entire video inside a fixed canvas without cropping. |
| `videos.background_color` | RGB color used to fill unused video canvas space in `contain` mode. |
| `still_images.resize_mode` | `original` preserves the source size; `contain` fits the entire image inside the canvas without cropping. |
| `still_images.background_color` | RGB color used to fill unused canvas space in `contain` mode. |
| `encoding.codec` | FFmpeg video codec for the final output. |
| `encoding.cq` | Constant quality value for codecs that use CQ, such as NVENC. |
| `encoding.crf` | Constant rate factor for codecs that use CRF, such as x264/x265. |
| `encoding.preset` | FFmpeg encoder preset. |
| `encoding.bframes` | Optional maximum number of B-frames, passed as FFmpeg `-bf`. Use `0` to disable B-frames. |
| `encoding.gop_size` | Optional GOP size, passed as FFmpeg `-g`. |
| `encoding.no_scenecut` | Disable adaptive scene-cut I-frames for NVENC. |
| `encoding.strict_gop` | Minimize GOP-to-GOP variation for NVENC. |
| `encoding.pixel_format` | Output pixel format, usually `yuv420p`. |
| `encoding.copy_audio` | Whether to copy audio from the input video. |
| `encoding.output_mode` | `composited` writes source media with overlays burned in; videos become `<stem>_output.mp4` and still images become `<stem>_output.jpg` or `.png`. `transparent_overlay` writes overlays only; videos become alpha-channel QuickTime Animation `<stem>_overlay.mov` and still images become alpha-channel `<stem>_overlay.png`. |
| `encoding.ffmpeg_binary` | Path to the FFmpeg executable. |
| `encoding.ffprobe_binary` | Path to the FFprobe executable. |
| `encoding.noautorotate` | Pass `-noautorotate` to FFmpeg/FFprobe inputs when true. Useful when action-camera rotation metadata should be ignored. |
| `styles.background` | Default overlay background style. Overlays can override it with their own `background`. |
| `styles.text` | Default text style inherited by text-based overlays. |

`fit_time_offsets` rules use uncorrected FIT timestamps and remain active until
the next rule. `offset_seconds` is the absolute offset for that interval, not an
amount added to the previous rule:

```json
"fit_time_offset_seconds": 0,
"fit_time_offsets": [
  {"from": "2024-09-28T13:24:23Z", "offset_seconds": 10493}
]
```

To use the internal clock recorded in FIT `timestamp_correlation` messages:

```json
"fit_timestamp_correlation": {
  "enabled": true
}
```

The correction is `corrected_record_time = raw_record_time - (timestamp -
system_timestamp)`. The full difference, including the initial difference, is
subtracted. Differences are linearly interpolated at the original record times;
the nearest endpoint difference is held outside the sample range. A single valid
sample applies a constant difference. No anchors, reference setting, scaling, or
smoothing are used. Subsecond timestamp fields are honored; `*_ms` takes
precedence over `fractional_*` if both representations are present.

This is an explicit clock conversion for rides where the internal clock matches
the media. It does not establish that the internal clock is accurate UTC.
When enabled, missing usable correlation data or conflicting mappings at the
same UTC time cause an error. Incomplete messages are skipped with a warning.
Correlations and records are read in one pass, and the source FIT is never edited.

The correlation correction is applied before manual FIT offsets and before
derived columns, route margins, maps, and graphs are built. Manual
`fit_time_offsets.from` boundaries still use the original, uncorrected FIT times,
and their selected offsets are added after the clock conversion. Video-only
`media_time_offsets` remains independent. Corrected records are sorted and, if
timestamps coincide, the later source record is retained; the number removed is
logged. Logs also show the correlation range, applied offsets, records outside
that range, and any backward steps before sorting. The FIT duration limit is
applied after correction. Omitted or disabled correlation settings preserve the
existing behavior without requiring correlation messages.

When `layout` is set, overlays are rendered at the reference size and each completed overlay layer is scaled during FFmpeg composition. If `layout` is omitted, overlay coordinates and sizes are used as fixed pixels for backward compatibility.

When `videos.resize_mode` is `contain`, every video output uses
`layout.reference_resolution`. Source frames are scaled uniformly and centered
without cropping, and unused space is filled with `videos.background_color`.
This keeps overlay sizes and positions identical across videos with different
resolutions or aspect ratios.

Still images use EXIF `DateTimeOriginal`, `DateTimeDigitized`, or `DateTime` as the shot time. EXIF offset tags are honored when present; otherwise EXIF timestamps are interpreted in the application display timezone. If no EXIF timestamp is available, the file modification time is used.

When `still_images.resize_mode` is `contain`, still images are scaled uniformly
and centered on `layout.reference_resolution` before overlays are composed.
The entire source image remains visible, and unused space is filled with
`still_images.background_color`, while overlay positions use the same layout.

`contact_sheet` samples each MP4 at `interval_seconds` and adds each JPEG/PNG
once. Samples are sorted by corrected capture time and rendered without FIT
overlays. Layout, margins, image format, and overwrite behavior are configurable.
`json_fields` maps prepared DataFrame columns to output names and can apply a
`multiplier` and `decimals`. Missing optional columns and values are omitted. Set
`processing.max_fit_duration_minutes` to `null` when covering a full ride.

`processing.media_time_offsets` applies stepped corrections to video metadata
times before looking up FIT data. `from` is a source MP4 file name in
`input.mp4_dir`; its `creation_time` becomes the start of that correction. The
same offset applies to later videos until another rule starts. Positive values
make the overlay use later FIT data; negative values use earlier FIT data.

```json
"media_time_offsets": [
  {
    "from": "DJI_20260607095018_0490_D.MP4",
    "offset_seconds": 60.5
  },
  {
    "from": "DJI_20260608123456_0530_D.MP4",
    "offset_seconds": 0.0
  }
]
```

Background style object:

| Key | Description |
| --- | --- |
| `type` | `solid` or `image`. |
| `path` | Image path. Required when `type` is `image`. |
| `color` | RGB solid background color, e.g. `[32, 32, 32]`. |
| `alpha` | Background opacity from `0.0` to `1.0`. Values below `1.0` generate an alpha-capable ProRes 4444 `.mov` overlay. |

Common overlay keys:

| Key | Description |
| --- | --- |
| `id` | Unique overlay identifier. Used in generated file names. |
| `type` | Overlay type: `time`, `metric`, `text`, `graph`, or `map`. |
| `enabled` | Whether this overlay is generated. |
| `x`, `y` | Overlay position in pixels on `layout.reference_resolution`; scaled for each input media file. |
| `width`, `height` | Overlay size in pixels on `layout.reference_resolution`; scaled for each input media file. Values must be even for video encoding. |
| `refresh_rate_hz` | Overlay video frame rate. Still images use only the frame for the image shot time. |
| `background` | Optional background override. Uses the same object format as `styles.background`. |

Shared text style keys:

| Key | Description |
| --- | --- |
| `position` | Text position in pixels. |
| `font_scale` | Legacy OpenCV-style scale; used only when `font_size` is omitted. |
| `font_size` | Pillow font size in pixels. |
| `font_path` | Optional path to a TrueType/OpenType font file. |
| `color` | RGB text color, e.g. `[255, 255, 255]`. |
| `thickness` | Text stroke thickness. |

`time` overlay:

| Key | Description |
| --- | --- |
| `background` | Optional background override. Use `{"type": "image", "path": "time_background.png"}` for an image background. |
| `timezone` | Display timezone, such as `Asia/Tokyo`. |
| `time_format` | `strftime` format string. |
| `text` | Text style object. |

`metric` overlay:

| Key | Description |
| --- | --- |
| `background` | Optional background override. Omit it to inherit `styles.background`. |
| `column` | Numeric DataFrame column to display. |
| `multiplier` | Value multiplier for unit conversion. |
| `value_format` | Python format string using `{value}`. `duration_margin` formats seconds as `+HH:MM` or `-HH:MM`; `{duration_margin}` embeds that formatted value inside a larger label. |
| `empty_text` | Text shown when no value is available. |
| `interpolation` | `linear` or `previous`. |
| `max_interpolation_gap_seconds` | Maximum gap allowed for linear interpolation. |
| `positive_color`, `negative_color` | Optional value colors used when both are set. |
| `text` | Text style object. |

`text` overlay:

| Key | Description |
| --- | --- |
| `background` | Optional background override. Omit it to inherit `styles.background`. |
| `column` | Text DataFrame column to display. |
| `empty_text` | Text shown when no value is available. |
| `text` | Text style object. |

`graph` overlay:

| Key | Description |
| --- | --- |
| `engine` | Optional. Defaults to `matplotlib_strip`, the sole graph engine. Remove legacy `"engine": "opencv"` to migrate. |
| `style_path` | Legacy per-graph `.mplstyle` reference. Use root-level `style_path` for a shared JSON theme. |
| `plot_type` | Currently `line`. |
| `line_draw_style` | `auto`, `linear`, or `steps-post`. |
| `column` | Numeric DataFrame column to graph. |
| `multiplier` | Y-value multiplier for unit conversion. |
| `value_format` | Current-value format string using `{value}`. |
| `viewport_mode` | `follow` for sliding window, or `overview` for full FIT range. |
| `follow_anchor_ratio` | Current-position ratio in `follow` mode. `1.0` is right edge, `0.5` is center. |
| `window_seconds` | Display width in seconds for `follow` mode. |
| `x_column` | Optional numeric column for the X axis, such as `distance` or `route_progress_m`. |
| `x_multiplier` | X-value multiplier for unit conversion. |
| `x_value_format` | X-axis label format string using `{value}`. |
| `y_min`, `y_max` | Optional fixed Y-axis bounds. |
| `interpolation` | Sampling method: `linear` or `previous`. |
| `max_interpolation_gap_seconds` | Maximum gap allowed for linear interpolation. |
| `sample_interval_seconds` | Optional graph sampling interval. Useful for `previous` sampling. |
| `background` | Optional graph background override. Omit it to inherit `styles.background`. |
| `plot_background_color` | RGB plot-area background color. |
| `grid_color`, `axis_color`, `line_color`, `text_color` | Grid, axis, line and value text colors (grid and axis colors apply to the fallback grid). |
| `line_thickness` | Graph line thickness. |
| `padding` | Plot padding `[left, top, right, bottom]`. |
| `strip_pixels_per_second` | Optional pixel density for `matplotlib_strip` follow mode. |
| `matplotlib_dpi` | DPI used for matplotlib rendering. |
| `show_axes` | Whether to render matplotlib axes. |
| `axes_layer_order` | `front` or `behind`. |
| `show_x_axis_labels` | Whether to show X-axis tick labels. |
| `show_current_marker` | Whether to draw the current-position vertical marker. |
| `current_marker_color`, `current_marker_thickness`, `current_marker_radius` | Current marker style. |
| `show_value` | Whether to display the current numeric value. |
| `value_text` | Text style object for the current value. |
| `show_poi` | Draw shared points of interest on `matplotlib_strip` graphs. POIs are anchored by GPX route progress and can be mapped to elapsed time, `distance`, or `route_progress_m` X axes. |
| `poi_position` | POI icon and label position: `top` (default) or `bottom`. |
| `poi_icon_size` | Optional overlay-specific POI PNG size `[width, height]`. Overrides `points_of_interest` icon sizes. |
| `poi_match_threshold_m` | Maximum nearest FIT-to-POI route-progress distance used when mapping POIs to elapsed time or another X column. Defaults to `300`. |
| `poi_text` | Text style object for POI labels. |
| `empty_text` | Text shown when no value is available. |

`map` overlay:

| Key | Description |
| --- | --- |
| `background` | Optional map background alpha override, e.g. `{"alpha": 0.65}`. Route, track, POIs, and current-position markers stay opaque. |
| `viewport_mode` | `follow` or `route_overview`. |
| `display_size_m` | Follow-mode map scale. |
| `track_margin_m` | Extra margin around the route for overview maps. |
| `gpx_path` | Optional GPX route path. Required when `show_route` is true. |
| `show_route` | Draw the planned GPX route. |
| `show_track` | Draw the traveled FIT track up to the current time. |
| `route_color`, `track_color` | RGB line colors. |
| `route_thickness`, `track_thickness` | Route and track line thickness. |
| `cache_dir` | Raster tile cache directory. |
| `icon`, `icon_size`, `directional_icons` | Current-position icon settings. |
| `use_icon` | Use icon marker when true; circle marker when false. |
| `circle_radius` | Circle marker radius. |
| `tile_source` | `osm` (default) or `gsi_photo` for GSI seamless aerial imagery. |
| `tile_zoom` | Tile zoom level. GSI imagery supports 14–18. |
| `direction_window_radius` | Number of surrounding FIT points used for direction smoothing. |
| `direction_change_confirmations` | Consecutive direction detections required before switching icon direction. |
| `direction_min_distance_m` | Minimum movement distance used for direction calculation. |
| `show_poi` | Draw shared points of interest on the map. |
| `poi_icon_size` | Optional overlay-specific POI PNG size `[width, height]`. Overrides `points_of_interest` icon sizes. |
| `poi_text` | Text style object for POI labels. |
| `debug` | Print map debug information. |

`features.grade`:

| Key | Description |
| --- | --- |
| `enabled` | Enable grade preprocessing. |
| `ride` | Grade calculated from FIT ride distance and altitude. |
| `route` | Grade calculated from GPX route progress and route altitude. |

Each `ride` / `route` object accepts:

| Key | Description |
| --- | --- |
| `enabled` | Enable this grade series. |
| `distance_column` | Distance/progress column used for the X axis. Defaults to `distance` for `ride`, `route_progress_m` for `route`. |
| `altitude_column` | Altitude column. Defaults to `altitude` for `ride`, `route_altitude_m` for `route`. |
| `column` | Generated grade column. Defaults to `grade_percent` for `ride`, `route_grade_percent` for `route`. |
| `window_m` | Distance window used to smooth grade calculation. Defaults to `200`. |

Route grade requires `features.route_progress.enabled: true` and
`features.route_progress.add_route_altitude: true`.

Grade can be displayed with a normal `metric` overlay:

```json
{
  "type": "metric",
  "column": "route_grade_percent",
  "value_format": "Route {value:+.1f}%",
  "empty_text": "--.-%"
}
```

`features.route_margin`:

| Key | Description |
| --- | --- |
| `enabled` | Enable route-margin preprocessing. |
| `gpx_path` | Planned route GPX path. |
| `target_speed_kmh` | Assumed target speed used to estimate arrival time. |
| `deadline_time` | Goal deadline in `YYYY-MM-DD HH:MM` local time (e.g. `"2026-05-12 21:30"`). Legacy `HH:MM` format is also accepted (inferred from the activity start date, rolling over to the next day if already past). |
| `timezone` | Timezone used for the deadline. |
| `off_route_threshold_m` | Maximum distance from GPX route before the point is treated as off route. |
| `search_ahead_m`, `search_behind_m` | Route matching search window. |
| `progress_column` | Route progress column to reuse or generate. Defaults to `route_progress_m`. |
| `column` | Name of the generated route-margin column. Defaults to `route_margin_seconds`. |

`search_ahead_m` and `search_behind_m` constrain route matching around the
previous matched GPX progress. For example, if the previous match was at
120.0 km and the settings are `search_ahead_m: 5000` and
`search_behind_m: 300`, the next FIT point is matched only between 119.7 km
and 125.0 km on the GPX route. This avoids jumping to a nearby but unrelated
part of a route at intersections, loops, and out-and-back sections.

Increase `search_ahead_m` when progress does not recover after GPS gaps or
long video gaps. Decrease it when matching jumps forward to a later nearby
section. Increase `search_behind_m` when real backtracking or detours should be
followed. Decrease it when matching is pulled back to an earlier nearby
section. These settings affect GPX route-progress matching only; they do not
change map zoom or visible map area.

Route margin is displayed with a normal `metric` overlay that references the generated column:

```json
{
  "id": "route_margin",
  "type": "metric",
  "column": "route_margin_seconds",
  "value_format": "Margin {duration_margin}",
  "positive_color": [80, 255, 80],
  "negative_color": [255, 80, 80]
}
```

`features.route_progress`:

| Key | Description |
| --- | --- |
| `enabled` | Enable GPX route matching. |
| `gpx_path` | Planned route GPX path. |
| `add_route_altitude` | Add `route_altitude_m` from GPX `<ele>` values. |
| `off_route_threshold_m` | Maximum distance from the GPX route before the point is treated as off route. |
| `search_ahead_m`, `search_behind_m` | Route matching search window. |
| `progress_column` | Name of the generated route progress column. Defaults to `route_progress_m`. |
| `altitude_column` | Name of the generated GPX altitude column. Defaults to `route_altitude_m`. |

`search_ahead_m` and `search_behind_m` have the same meaning as in
`features.route_margin`: they define how far forward and backward from the
previous matched GPX progress the next FIT point may be matched.

`features.traffic_signals`:

| Key | Description |
| --- | --- |
| `enabled` | Enable traffic-signal preprocessing. |
| `route_source` | `gpx` for planned route, or `fit` for the recorded track. |
| `gpx_path` | GPX path used when `route_source` is `gpx`. |
| `cache_dir` | Overpass response cache directory. |
| `bucket_distance_m` | Distance bucket size for signal counts. |
| `signal_match_threshold_m` | Maximum signal-to-route distance. |
| `route_match_threshold_m` | Maximum FIT-to-route matching distance. |
| `bbox_margin_m` | Extra margin around route bbox for Overpass queries. |
| `overpass_url` | Overpass API endpoint. |
| `column` | Name of the generated signal-count column. |

`features.place_names`:

| Key | Description |
| --- | --- |
| `enabled` | Enable boundary-based place-name preprocessing. |
| `source` | Currently `osm_pbf`. |
| `route_source` | `gpx` for planned route, or `fit` for the recorded track. |
| `gpx_path` | GPX path used when `route_source` is `gpx`. |
| `pbf_path` | Local OSM `.osm.pbf` extract path, such as a country extract. |
| `cache_dir` | OSM feature cache directory. |
| `admin_levels` | OSM administrative boundary levels to load and concatenate in that order. For Japanese prefecture + municipality, use `[4, 7]`; for municipality only, use `[7]`. |
| `bbox_margin_m` | Extra margin around the route bbox when building a route-scoped cache. |
| `name_tags` | Ordered OSM name tags to prefer, e.g. `["name:ja", "name", "name:en"]`. |
| `column` | Name of the generated place-name column. Defaults to `place_name`. |

`points_of_interest`:

| Key | Description |
| --- | --- |
| `enabled` | Enable shared POI loading. |
| `gpx_path` | Optional default GPX path used to resolve manual POIs. |
| `sources` | External POI sources. Currently supports `{"type": "gpx_wpt"}`. |
| `items` | Manually defined POIs. Each item needs `id` and either `distance_m` or `lat`/`lon`. |

GPX WPT sources can set `label_field` to `name` (default), `desc`, or `cmt`; an empty selected field falls back to `<name>`. Set `match_order` to `true` when WPTs follow route order and repeated/parallel route sections must be disambiguated. When `features.next_poi` is enabled, its `sources`, `waypoint_types`, and `name_patterns` filters are shared by next-POI calculation and overlay POI rendering. Marker priority is `icon` PNG, then `emoji`, then a fallback white circle. Manual POIs can set `label`, `emoji`, `icon`, `icon_size`, `distance_m`, or `lat`/`lon`; emoji rendering depends on the configured font. POIs are kept separately from the FIT-derived DataFrame and are passed directly to overlays.

## Metric and Graph Columns

`metric` and `graph` overlays can use numeric FIT-derived columns and registered
route-feature columns.

Examples:

```json
{
  "type": "metric",
  "column": "heart_rate",
  "value_format": "{value:.0f}"
}
```

```json
{
  "type": "graph",
  "column": "power",
  "value_format": "{value:.0f} W"
}
```

Use `multiplier` for unit conversion:

- Speed from m/s to km/h: `"multiplier": 3.6`
- Distance from m to km: `"multiplier": 0.001`

Common FIT columns include `speed`, `distance`, `altitude`, `heart_rate`, `cadence`, `power`, and `temperature`. Derived FIT columns such as `route_progress_m`, `route_altitude_m`, `route_margin_seconds`, `grade_percent`, and `route_grade_percent` can also be displayed or graphed. Distance-indexed route features such as `traffic_signal_count_per_km` use the same `column` interface without being stored in the FIT DataFrame.

Text feature columns, such as `place_name`, are displayed with a `text` overlay:

```json
{
  "type": "text",
  "column": "place_name",
  "empty_text": "-"
}
```

Graph POIs are defined by GPX route distance. When the graph X axis is elapsed time or another column such as `distance`, the renderer finds the nearest FIT row by `route_progress_m` and uses that row's timestamp or X-column value.

Use `route_progress_m` as the X axis when graph POIs should line up directly with GPX planned-route distances:

```json
{
  "type": "graph",
  "engine": "matplotlib_strip",
  "viewport_mode": "overview",
  "x_column": "route_progress_m",
  "x_multiplier": 0.001,
  "column": "traffic_signal_count_per_km",
  "show_poi": true,
  "poi_icon_size": [20, 20]
}
```

Shared POIs can be loaded from GPX waypoints and mixed with manual entries:

```json
"points_of_interest": {
  "enabled": true,
  "sources": [
    {
      "type": "gpx_wpt",
      "gpx_path": "route.gpx",
      "emoji": "📍"
    }
  ],
  "items": [
    {
      "id": "pc2",
      "label": "PC2",
      "icon": "assets/pc.png",
      "icon_size": [28, 28],
      "distance_m": 87000
    }
  ]
}
```

## Traffic Signal Graph

Traffic signal features are optional and controlled by:

```json
"features": {
  "traffic_signals": {
    "enabled": true,
    "route_source": "gpx",
    "gpx_path": "route.gpx",
    "bucket_distance_m": 1000,
    "signal_match_threshold_m": 50,
    "column": "traffic_signal_count_per_km"
  }
}
```

The implementation:

- Fetches `highway=traffic_signals` from Overpass for the route bounding box.
- Caches the result under `cache/osm_features`.
- Matches signals within `signal_match_threshold_m` of the route.
- Counts raw signal nodes per `bucket_distance_m`; no clustering is applied yet.
- Stores `traffic_signal_count_per_km` in a route-distance-indexed feature profile.
- Uses FIT `route_progress_m` to resolve the current value for metrics and JSON output, while overview graphs draw the complete GPX route profile even when the FIT activity ends early.

If an overlay references `traffic_signal_count_per_km` while `features.traffic_signals.enabled` is false, config loading fails with an explicit error.

## Place Names

Place-name features are optional and controlled by `features.place_names`. They read administrative boundaries from a local OSM `.osm.pbf` file, cache the boundary index under `cache/osm_features`, and add a text column such as `place_name` to the overlay DataFrame.

```json
"features": {
  "place_names": {
    "enabled": true,
    "source": "osm_pbf",
    "route_source": "gpx",
    "gpx_path": "route.gpx",
    "pbf_path": "data/osm/japan-latest.osm.pbf",
    "admin_levels": [4, 7],
    "column": "place_name"
  }
}
```

Use a `text` overlay to display the generated column. For long routes, prebuilding the boundary cache avoids rebuilding it during video generation:

```bash
python build_place_cache.py --config overlay_config.json
```

## Sample Assets

Image assets such as `icon.png`, `icon_north.png`, `poi_pin.png`, and
`time_background.png` are intentionally not included in the public repository.
The example config references these names as placeholders. Provide your own
local PNG/JPG files, or change the config to use solid backgrounds and circle
map markers.

## Development Checks

Basic syntax/config checks:

```bash
python -m compileall -q fit_overlay fit2mp4.py build_place_cache.py
python -m json.tool overlay_config.example.json >/dev/null
```

---

# 日本語

FITの走行データ、GPX予定ルート、OpenStreetMap、グラフ、OSM由来の特徴量を動画や静止画に重ねるためのツールです。

## Windows x64 インストーラ

配布された `FitVideoOverlay-<バージョン>-win-x64-Setup.exe` を実行し、
スタートメニューから「FIT Video Overlay」を起動します。Python 3.14、GUIを含む
ライブラリ、FFmpeg、FFprobe はインストーラに同梱されています。
インストール先はユーザーごとの `%LOCALAPPDATA%\Programs\FitVideoOverlay` です。
アプリを終了してから、Windowsの「インストールされているアプリ」で削除できます。

「新規」で書き込み可能な場所にJSONを作り、「素材・出力先」で素材フォルダー、
FITファイル、出力先を設定します。既存のJSONは「開く」で選べます。指定された
FFmpeg、FFprobe が見つからない場合は同梱版を使います。既存の動画設定では
`processing.overlay_backend` を `temp_files` にします。プロジェクト固有の
GPX、地図データ、アイコン、テーマなどはJSONと一緒に用意してください。

### 配布用EXEのビルド（開発者向け）

Windows x64 で uv、Python 3.14、Cartopy のビルド用 MSVC と Windows SDK、
NSIS 3（日本語対応）、展開済みの Gyan FFmpeg 静的ビルドを用意します。
リポジトリ直下から PowerShell で実行します。

```powershell
.\packaging\windows\build.ps1 -FFmpegDir "C:\tools\ffmpeg-9.1-full_build"
```

`-FFmpegDir` は `bin`、`LICENSE`、`README.txt` を含むフォルダーです。
NSISの場所は `-MakeNSIS` で指定できます。スクリプトは一時環境で
`uv sync --locked --extra gui --no-dev` を実行し、`dist` にEXEを作成します。
同梱したパッケージの一覧はインストール先の `app/packages.txt`、
FFmpeg のライセンスとビルド情報は `app/bin` にあります。

## 機能

- JSON設定によるMP4動画・JPEG/PNG静止画向けオーバーレイレイアウト
- FIT由来DataFrameの任意の数値列を使った数値表示
- FIT列または前処理で追加した特徴量列を使ったグラフ表示
- 現在地追従表示とルート全体表示に対応したOpenStreetMapオーバーレイ
- ルート進捗、貯金時間、ルート沿いOSM特徴量集計など、GPXを使った任意のルート特徴量
- ローカルOSM `.osm.pbf` extractを使った行政境界ベースの地名表示
- OSMタイル、Overpass特徴量レスポンス、ローカルOSM特徴量インデックスのキャッシュ
- Pillowによる文字描画と任意TrueTypeフォント指定
- 動画と静止画を時系列に統合したコンタクトシートとJSONメタデータ生成

## 必要なもの

- uvとPython 3.14系（`.python-version`では現行環境と同じ3.14.0を指定）
- FFmpeg / FFprobe、使用するフォント
- Cartopyのソースビルド用C++開発環境

```bash
uv sync --locked
uv run --locked python fit2mp4.py --config overlay_config.json
uv run --locked python -m pytest -q
```

`pyproject.toml`と`uv.lock`を基準に依存関係を復元します。
既存の`.venv`を保持する場合は、同期前に`UV_PROJECT_ENVIRONMENT`で別の保存先を
指定してください。今回の検証では既存環境を変更せず、一時領域へ環境を構築しています。

現行Conda環境のPython・NumPyなどのバージョンを維持していますが、OpenCVのみ
PyPI版の依存制約に合わせ4.13.0.92へ変更しています。Cartopy 0.25.0はPython 3.14用の
ビルド済みwheelがないため、WindowsではC++ Build Tools等が必要です。
Windows実機でのインストール・実行は未検証です。並列処理を試す際は
`process_start_method: "spawn"`と`overlay_backend: "temp_files"`を指定し、
FFmpeg・入力・フォントのパスもWindows用に変更してください。

`requirements.txt`はuv.lockから生成する互換用ファイルです。更新方法と環境の差異は
上の「Requirements and reproducible environment」を参照してください。

## 使い方

サンプル設定をコピーし、自分の環境のパスに書き換えます。

```bash
cp overlay_config.example.json overlay_config.json
```

実行:

```bash
python fit2mp4.py --config overlay_config.json
```

FITデータ読み込み、実地図描画、動画エンコードをせず、配置確認用の軽量プレビューを
生成できます。

```bash
python fit2mp4.py --config overlay_config.json --preview-layout
```

デフォルトでは `input.output_dir/overlay_layout_preview.png` に出力します。
出力先を変える場合は `--preview-output` を指定します。

時系列コンタクトシートとFIT派生データJSONだけを生成できます。

```bash
python fit2mp4.py --config overlay_config.json --contact-sheet-only
```

このCLI指定は `contact_sheet.enabled` より優先されます。通常実行では
`contact_sheet.enabled=true` の場合だけ、既存出力に加えて生成します。

JSONを使わず、組み込みのデフォルトレイアウトで実行することもできます。

```bash
python fit2mp4.py /path/to/media_dir /path/to/activity.fit /path/to/output_dir
```

## 設定メモ

- `overlay_config.json` はローカルパスを含みやすいためGit管理から除外しています。
- 公開用テンプレートとして `overlay_config.example.json` を使ってください。
- `cache/tiles` にはOSMと国土地理院の地図タイルが保存されます。
- `cache/osm_features` にはOverpassから取得した信号位置や、ローカルOSM由来の地名境界インデックスなどが保存されます。
- `.fit`, `.gpx`, 動画・静止画ファイルは大きい/個人情報を含みやすいため、デフォルトで除外しています。

## 設定リファレンス

トップレベル設定:

| キー | 説明 |
| --- | --- |
| `input.mp4_dir` | 入力MP4、JPEG、PNGファイルを置いたディレクトリ。 |
| `input.fit_path` | データソースにするFITファイル。 |
| `input.output_dir` | 生成したoverlayと最終メディアの出力先。 |
| `processing.default_refresh_rate_hz` | overlayごとの指定がない場合のデフォルト更新レート。 |
| `processing.fit_time_offset_seconds` | カメラ同期用にFIT時刻へ加える補正秒数。 |
| `processing.fit_time_offsets` | 補正前のFIT時刻を基準に段階的な補正を指定します。各項目はタイムゾーン付きISO 8601形式の `from` と、区間の絶対補正値 `offset_seconds` を持ちます。 |
| `processing.fit_timestamp_correlation.enabled` | `timestamp_correlation`を使い、FITの走行レコード時刻を機器の内部時計へ変換します。省略時は`false`。 |
| `processing.media_time_offsets` | 動画メタデータ時刻へ段階的に加える補正。各項目は `from` と `offset_seconds` を持ちます。静止画入力には適用されません。 |
| `processing.max_fit_duration_minutes` | 読み込むFITの最大時間。`null` なら全体を読み込みます。 |
| `processing.max_parallel_videos` | 同時に処理する動画数の上限。並列動画処理にはLinuxまたはWSL2が必要です。 |
| `still_exports` | 動画からの静止画書き出し設定。`enabled`, `positions`, `interval_seconds` を指定できます。 |
| `contact_sheet` | 元動画・静止画の時系列コンタクトシートとJSON。相対 `output_dir` は `input.output_dir` の下として解決します。 |
| `layout.reference_resolution` | overlay配置の基準にするメディアサイズ。例: `[3840, 2160]`。 |
| `videos.resize_mode` | `original` は元サイズを維持し、`contain` は動画全体を切り取らず固定canvas内へ収めます。 |
| `videos.background_color` | `contain` で生じる動画の余白を埋めるRGB背景色。 |
| `still_images.resize_mode` | `original` は元サイズを維持し、`contain` は静止画全体を切り取らずcanvas内へ収めます。 |
| `still_images.background_color` | `contain` で生じる余白を埋めるRGB背景色。 |
| `layout.scale_mode` | 配置のスケール方式。`fit` は入力メディアの解像度に合わせてoverlayを等倍率で拡大縮小します。 |
| `encoding.codec` | 最終出力に使うFFmpeg動画codec。 |
| `encoding.cq` | NVENCなどCQ系codec向けの品質値。 |
| `encoding.crf` | x264/x265などCRF系codec向けの品質値。 |
| `encoding.preset` | FFmpeg encoder preset。 |
| `encoding.bframes` | Bフレーム最大数。省略時はencoderの既定値、`0`でBフレームを無効化します。 |
| `encoding.gop_size` | GOPサイズ。FFmpegの`-g`へ渡します。 |
| `encoding.no_scenecut` | NVENCのscene cutによるIフレーム自動挿入を無効化します。 |
| `encoding.strict_gop` | NVENCのGOP間の変動を最小化します。 |
| `encoding.pixel_format` | 出力pixel format。通常は `yuv420p`。 |
| `encoding.copy_audio` | 入力動画の音声を最終出力へコピーするか。 |
| `encoding.output_mode` | `composited` は入力メディアにoverlayを焼き込みます。動画は `<stem>_output.mp4`、静止画は `<stem>_output.jpg` または `.png` です。`transparent_overlay` はoverlayだけを出力します。動画はアルファチャンネル付きQuickTime Animationの `<stem>_overlay.mov`、静止画はアルファチャンネル付き `<stem>_overlay.png` です。 |
| `encoding.ffmpeg_binary` | FFmpeg実行ファイルのパス。 |
| `encoding.ffprobe_binary` | FFprobe実行ファイルのパス。 |
| `encoding.noautorotate` | trueの場合、FFmpeg/FFprobe入力に `-noautorotate` を渡します。アクションカメラの回転メタデータを無視したい場合に使います。 |
| `styles.background` | overlay背景のデフォルト設定。各overlayの `background` で上書きできます。 |
| `styles.text` | 文字系overlayが継承するデフォルト文字スタイル。 |

`fit_time_offsets` の判定には補正前のFIT時刻を使い、各ルールは次のルールまで
有効です。`offset_seconds` は前のルールへの加算値ではなく、その区間に適用する
絶対補正値です。

```json
"fit_time_offset_seconds": 0,
"fit_time_offsets": [
  {"from": "2024-09-28T13:24:23Z", "offset_seconds": 10493}
]
```

FITの`timestamp_correlation`に記録された内部時計へ変換する場合は、次を指定します。

```json
"fit_timestamp_correlation": {
  "enabled": true
}
```

補正式は`補正後record時刻 = 元record時刻 − (timestamp − system_timestamp)`です。
最初の時計差も含めて、そのまま差し引きます。各recordの元時刻における時計差を
前後の相関データで線形補間し、相関データの範囲外では端の差を維持します。
有効な相関が1件だけなら一定の差を適用します。アンカー・reference・倍率・平滑化の
設定はありません。小数秒フィールドにも対応し、`*_ms`と`fractional_*`の両方が
ある場合は`*_ms`を優先します。

これは、内部時計がメディアと一致するライド向けに明示的に選択する時刻変換です。
内部時計が正確なUTCであると保証するものではありません。有効時に利用できる
相関データがない場合や、同一UTCに異なる内部時計がある場合はエラーにします。
一部フィールドが欠けたメッセージは警告して除外します。走行レコードと相関データは
1回の読込で取得し、元FITファイルは変更しません。

時刻相関補正の後に手動のFIT補正を加算し、その時刻で派生列・貯金・地図・グラフを
計算します。`fit_time_offsets.from`の判定には、相関補正前の元FIT時刻を使います。
動画専用の`media_time_offsets`は独立して適用できます。補正後は時刻順に並べ、
時刻が重複する場合は元FITの後のレコードを残し、除外件数をログに記録します。
相関データの期間・補正秒数・範囲外のレコード数・並べ替え前の時刻逆転数もログに
記録します。FITの最大読込時間は補正後に適用します。設定を省略、または無効に
すると従来どおりに動作し、相関データも不要です。

`layout` を指定した場合、overlayは基準サイズで描画され、完成したoverlayレイヤー全体をFFmpeg合成時に拡大縮小します。`layout` を省略した場合は、後方互換のため座標とサイズを固定pxとして扱います。

`videos.resize_mode` を `contain` にすると、すべての動画出力が
`layout.reference_resolution` に統一されます。元動画は切り取らず縦横比を保って
中央配置され、余白は `videos.background_color` で埋められます。canvasと
overlayが同じ基準解像度を使うため、解像度や縦横比が異なる動画間でも
overlayのサイズと位置が一致します。

静止画の時刻はEXIFの `DateTimeOriginal`、`DateTimeDigitized`、`DateTime` の順に使います。EXIFの時差タグがあればそれを反映し、なければアプリケーションの表示タイムゾーンとして解釈します。EXIF時刻がない場合はファイル更新時刻を使います。

`still_images.resize_mode` を `contain` にすると、静止画はoverlay合成前に
縦横比を保ったまま `layout.reference_resolution` 内へ中央配置されます。
元画像は切り取られず、余白は `still_images.background_color` で埋められます。
動画と静止画のoverlay位置も同じ基準解像度上で一致します。

`contact_sheet` は各MP4を `interval_seconds` ごとに抽出し、JPEG/PNGは
1ファイルにつき1回追加します。補正後の撮影時刻順に並べ、FIT overlayを
合成していない元画像を使います。`json_fields` では準備済みDataFrameの列、
出力名、`multiplier`、`decimals` を指定できます。存在しない任意列や欠損値は
JSONから省略されます。ブルベ全体を対象にする場合は
`processing.max_fit_duration_minutes` を `null` にしてください。

`processing.media_time_offsets` は、FITデータ参照前に動画メタデータ時刻へ
段階的な補正を加えます。`from` は `input.mp4_dir` 内のMP4ファイル名で、
その動画の `creation_time` 以降の動画に同じ補正が適用されます。次の
ルールが始まると補正値が切り替わります。正の値はより未来のFITデータを
使い、負の値はより過去のFITデータを使います。

```json
"media_time_offsets": [
  {
    "from": "DJI_20260607095018_0490_D.MP4",
    "offset_seconds": 60.5
  },
  {
    "from": "DJI_20260608123456_0530_D.MP4",
    "offset_seconds": 0.0
  }
]
```

背景スタイル設定:

| キー | 説明 |
| --- | --- |
| `type` | `solid` または `image`。 |
| `path` | 画像パス。`type` が `image` の場合に必要です。 |
| `color` | 単色背景のRGB色。例: `[32, 32, 32]`。 |
| `alpha` | 背景の不透明度。`0.0` から `1.0`。`1.0` 未満ではアルファ対応のProRes 4444 `.mov` overlayを生成します。 |

overlay共通設定:

| キー | 説明 |
| --- | --- |
| `id` | overlayの一意なID。生成ファイル名にも使われます。 |
| `type` | overlay種別。`time`, `metric`, `text`, `graph`, `map`。 |
| `enabled` | このoverlayを生成するか。 |
| `x`, `y` | `layout.reference_resolution` 上の配置位置。入力メディアごとにスケールされます。 |
| `width`, `height` | `layout.reference_resolution` 上のoverlayサイズ。入力メディアごとにスケールされます。動画エンコードのため偶数で指定します。 |
| `refresh_rate_hz` | overlay動画のフレームレート。静止画ではその時刻の1フレームだけを使います。 |
| `background` | 任意の背景上書き設定。`styles.background` と同じ形式です。 |

文字スタイル共通設定:

| キー | 説明 |
| --- | --- |
| `position` | 文字の描画位置。単位はpx。 |
| `font_scale` | 旧OpenCV風の拡大率。`font_size` 省略時の互換用です。 |
| `font_size` | Pillowで使うフォントサイズ。 |
| `font_path` | 任意のTrueType/OpenTypeフォントファイル。 |
| `color` | RGB文字色。例: `[255, 255, 255]`。 |
| `thickness` | 文字の縁取り太さ。 |

`time` overlay:

| キー | 説明 |
| --- | --- |
| `background` | 任意の背景上書き設定。画像背景なら `{"type": "image", "path": "time_background.png"}` を指定します。 |
| `timezone` | 表示タイムゾーン。例: `Asia/Tokyo`。 |
| `time_format` | `strftime` 形式の時刻フォーマット。 |
| `text` | 文字スタイル設定。 |

`metric` overlay:

| キー | 説明 |
| --- | --- |
| `background` | 任意の背景上書き設定。省略時は `styles.background` を継承します。 |
| `column` | 表示する数値DataFrame列。 |
| `multiplier` | 単位変換用の倍率。 |
| `value_format` | `{value}` を使うPython format文字列。`duration_margin` は秒数を `+HH:MM` / `-HH:MM` 形式にします。`{duration_margin}` を使うと、その表示をラベル内に埋め込めます。 |
| `empty_text` | 値がない場合に表示する文字。 |
| `interpolation` | `linear` または `previous`。 |
| `max_interpolation_gap_seconds` | 線形補間を許可する最大レコード間隔。 |
| `positive_color`, `negative_color` | 両方を指定した場合の正値/負値の文字色。 |
| `text` | 文字スタイル設定。 |

`text` overlay:

| キー | 説明 |
| --- | --- |
| `background` | 任意の背景上書き設定。省略時は `styles.background` を継承します。 |
| `column` | 表示する文字列DataFrame列。 |
| `empty_text` | 値がない場合に表示する文字。 |
| `text` | 文字スタイル設定。 |

`graph` overlay:

| キー | 説明 |
| --- | --- |
| `engine` | 省略可。グラフは `matplotlib_strip` で描画します。旧設定の `"engine": "opencv"` は削除してください。 |
| `style_path` | 移行用のグラフ単位の `.mplstyle` 参照。共通JSONテーマはルートの `style_path` で指定します。 |
| `plot_type` | 現在は `line`。 |
| `line_draw_style` | `auto`, `linear`, `steps-post`。 |
| `column` | グラフ化する数値DataFrame列。 |
| `multiplier` | Y値の単位変換倍率。 |
| `value_format` | 現在値表示用の `{value}` format文字列。 |
| `viewport_mode` | `follow` はスライド表示、`overview` はFIT全体表示。 |
| `follow_anchor_ratio` | `follow` 時の現在位置。`1.0` は右端、`0.5` は中央。 |
| `window_seconds` | `follow` 時の表示時間幅。 |
| `x_column` | 任意のX軸列。例: `distance`, `route_progress_m`。 |
| `x_multiplier` | X値の単位変換倍率。 |
| `x_value_format` | X軸ラベル用の `{value}` format文字列。 |
| `y_min`, `y_max` | Y軸の固定範囲。省略時は自動。 |
| `interpolation` | サンプリング方法。`linear` または `previous`。 |
| `max_interpolation_gap_seconds` | 線形補間を許可する最大レコード間隔。 |
| `sample_interval_seconds` | グラフ用の再サンプリング間隔。 |
| `background` | 任意のグラフ背景上書き設定。省略時は `styles.background` を継承します。 |
| `plot_background_color` | プロット領域のRGB背景色。 |
| `grid_color`, `axis_color`, `line_color`, `text_color` | グリッド、軸、系列、値表示の色。グリッド色と軸色は簡易グリッドで使用します。 |
| `line_thickness` | 線の太さ。 |
| `padding` | プロット余白 `[left, top, right, bottom]`。 |
| `strip_pixels_per_second` | `matplotlib_strip` のfollow表示用pixel密度。 |
| `matplotlib_dpi` | matplotlib描画DPI。 |
| `show_axes` | matplotlib軸を表示するか。 |
| `axes_layer_order` | 軸レイヤーの重ね順。`front` または `behind`。 |
| `show_x_axis_labels` | X軸ラベルを表示するか。 |
| `show_current_marker` | 現在位置の縦線・点を表示するか。 |
| `current_marker_color`, `current_marker_thickness`, `current_marker_radius` | 現在位置マーカーのスタイル。 |
| `show_value` | 現在値テキストを表示するか。 |
| `value_text` | 現在値テキストのスタイル設定。 |
| `show_poi` | `matplotlib_strip` グラフに共通POIを表示するか。POIはGPXルート進捗を基準に、経過時間、`distance`、`route_progress_m` のX軸へ変換して表示できます。 |
| `poi_position` | POIアイコンとラベルの位置。`top`（デフォルト）または `bottom`。 |
| `poi_icon_size` | overlayごとのPOI PNGサイズ `[width, height]`。`points_of_interest` 側のアイコンサイズを上書きします。 |
| `poi_match_threshold_m` | POIを経過時間や別のX軸列へ変換するときに許容する、FIT側ルート進捗との最大距離。デフォルトは `300`。 |
| `poi_text` | POIラベルの文字スタイル設定。 |
| `empty_text` | 値がない場合に表示する文字。 |

`map` overlay:

| キー | 説明 |
| --- | --- |
| `background` | 地図背景のアルファ上書き設定。例: `{"alpha": 0.65}`。ルート、軌跡、POI、現在地マーカーは不透明のままです。 |
| `viewport_mode` | `follow` または `route_overview`。 |
| `display_size_m` | follow表示時の地図スケール。 |
| `track_margin_m` | overview地図でルート周辺に加える余白。 |
| `gpx_path` | GPXルートパス。`show_route` がtrueの場合は必須。 |
| `show_route` | GPX予定ルートを描画するか。 |
| `show_track` | 現在時刻までのFIT軌跡を描画するか。 |
| `route_color`, `track_color` | RGB線色。 |
| `route_thickness`, `track_thickness` | ルート線・軌跡線の太さ。 |
| `cache_dir` | 地図タイルのキャッシュディレクトリ。 |
| `icon`, `icon_size`, `directional_icons` | 現在地アイコン設定。 |
| `use_icon` | trueならアイコン、falseなら円マーカーを使います。 |
| `circle_radius` | 円マーカー半径。 |
| `tile_source` | `osm`（既定）または `gsi_photo`（国土地理院の全国最新写真）。standalone の全画面地図にも、小窓にも個別に指定できます。 |
| `tile_zoom` | タイルのズームレベル。航空写真は14〜18。 |
| `direction_window_radius` | 方向計算に使う前後FIT点数。 |
| `direction_change_confirmations` | アイコン方向変更に必要な連続検出回数。 |
| `direction_min_distance_m` | 方向計算に使う最小移動距離。 |
| `show_poi` | 地図上に共通POIを表示するか。 |
| `poi_icon_size` | overlayごとのPOI PNGサイズ `[width, height]`。`points_of_interest` 側のアイコンサイズを上書きします。 |
| `poi_text` | POIラベルの文字スタイル設定。 |
| `debug` | 地図debug情報を出力するか。 |

`features.grade`:

| キー | 説明 |
| --- | --- |
| `enabled` | 斜度の前処理を有効にするか。 |
| `ride` | FIT実走距離と高度から計算する実走斜度。 |
| `route` | GPXルート進捗とルート高度から計算するルート斜度。 |

`ride` / `route` の各オブジェクトでは以下を指定できます。

| キー | 説明 |
| --- | --- |
| `enabled` | この斜度系列を有効にするか。 |
| `distance_column` | 距離・進捗列。`ride` のデフォルトは `distance`、`route` のデフォルトは `route_progress_m`。 |
| `altitude_column` | 高度列。`ride` のデフォルトは `altitude`、`route` のデフォルトは `route_altitude_m`。 |
| `column` | 生成する斜度列名。`ride` のデフォルトは `grade_percent`、`route` のデフォルトは `route_grade_percent`。 |
| `window_m` | 斜度計算を平滑化する距離窓。デフォルトは `200`。 |

ルート斜度には `features.route_progress.enabled: true` と
`features.route_progress.add_route_altitude: true` が必要です。

斜度は通常の `metric` overlay で表示できます。

```json
{
  "type": "metric",
  "column": "route_grade_percent",
  "value_format": "Route {value:+.1f}%",
  "empty_text": "--.-%"
}
```

`features.route_margin`:

| キー | 説明 |
| --- | --- |
| `enabled` | 貯金時間の前処理を有効にするか。 |
| `gpx_path` | 予定ルートGPXパス。 |
| `target_speed_kmh` | 到着予測に使う想定速度。 |
| `deadline_time` | ゴール制限時刻。ローカル時刻の `YYYY-MM-DD HH:MM` 形式（例： `"2026-05-12 21:30"`）。後方互換として `HH:MM` 形式も有効（開始日を基準に翻日分は自動繰り上げ）。 |
| `timezone` | 制限時刻に使うタイムゾーン。 |
| `off_route_threshold_m` | GPXルートから外れたとみなす距離。 |
| `search_ahead_m`, `search_behind_m` | ルートマッチングの探索範囲。 |
| `progress_column` | 再利用または生成するルート進捗列。デフォルトは `route_progress_m`。 |
| `column` | 生成する貯金時間列名。デフォルトは `route_margin_seconds`。 |

`search_ahead_m` と `search_behind_m` は、前回マッチしたGPX進捗距離の
周辺だけを次の探索対象にするための設定です。たとえば前回のマッチが
120.0 km地点で、`search_ahead_m: 5000`, `search_behind_m: 300` の場合、
次のFIT点はGPX上の119.7 kmから125.0 kmの範囲だけでマッチングされます。
これにより、交差、ループ、往復区間などで近くにある別区間へ飛ぶことを
抑えます。

GPS欠落後や動画間隔が長い箇所で進捗が復帰しない場合は
`search_ahead_m` を大きくします。先の近接区間へワープする場合は
小さくします。実際の戻りや寄り道を追従したい場合は
`search_behind_m` を大きくします。過去の近接区間へ吸われる場合は
小さくします。この設定はGPXルート進捗のマッチング範囲だけに効き、
地図のズームや表示範囲は変えません。

貯金時間は、生成された列を通常の `metric` overlay で参照して表示します。

```json
{
  "id": "route_margin",
  "type": "metric",
  "column": "route_margin_seconds",
  "value_format": "貯金時間 {duration_margin}",
  "positive_color": [80, 255, 80],
  "negative_color": [255, 80, 80]
}
```

`features.route_progress`:

| キー | 説明 |
| --- | --- |
| `enabled` | GPXルートマッチングを有効にするか。 |
| `gpx_path` | 予定ルートGPXパス。 |
| `add_route_altitude` | GPXの `<ele>` から `route_altitude_m` を追加するか。 |
| `off_route_threshold_m` | GPXルートから外れたとみなす距離。 |
| `search_ahead_m`, `search_behind_m` | ルートマッチングの探索範囲。 |
| `progress_column` | 生成するルート進捗列名。デフォルトは `route_progress_m`。 |
| `altitude_column` | 生成するGPX高度列名。デフォルトは `route_altitude_m`。 |

`search_ahead_m` と `search_behind_m` は `features.route_margin` と同じ意味です。
前回マッチしたGPX進捗距離から、次のFIT点を前方・後方に何mまで探すかを
指定します。

`features.traffic_signals`:

| キー | 説明 |
| --- | --- |
| `enabled` | 信号特徴量前処理を有効にするか。 |
| `route_source` | `gpx` は予定ルート、`fit` は実走軌跡。 |
| `gpx_path` | `route_source` が `gpx` の場合に使うGPXパス。 |
| `cache_dir` | Overpassレスポンスキャッシュディレクトリ。 |
| `bucket_distance_m` | 信号数を集計する距離区間。 |
| `signal_match_threshold_m` | 信号をルートに紐づける最大距離。 |
| `route_match_threshold_m` | FIT現在地をルートに紐づける最大距離。 |
| `bbox_margin_m` | Overpass問い合わせbboxに追加する余白。 |
| `overpass_url` | Overpass API endpoint。 |
| `column` | 生成する信号数列名。 |

`features.place_names`:

| キー | 説明 |
| --- | --- |
| `enabled` | 行政境界ベースの地名前処理を有効にするか。 |
| `source` | 現在は `osm_pbf`。 |
| `route_source` | `gpx` は予定ルート、`fit` は実走軌跡。 |
| `gpx_path` | `route_source` が `gpx` の場合に使うGPXパス。 |
| `pbf_path` | ローカルOSM `.osm.pbf` extractのパス。 |
| `cache_dir` | OSM特徴量キャッシュディレクトリ。 |
| `admin_levels` | 読み込んで順番に連結するOSM行政境界レベル。日本の都道府県+市町村なら `[4, 7]`、市町村のみなら `[7]`。 |
| `bbox_margin_m` | ルート範囲キャッシュ作成時にbboxへ追加する余白。 |
| `name_tags` | 優先するOSM nameタグ。例: `["name:ja", "name", "name:en"]`。 |
| `column` | 生成する地名列名。デフォルトは `place_name`。 |

`points_of_interest`:

| キー | 説明 |
| --- | --- |
| `enabled` | 共通POI読み込みを有効にするか。 |
| `gpx_path` | 手動POIの解決に使う任意のデフォルトGPXパス。 |
| `sources` | 外部POIソース。現在は `{"type": "gpx_wpt"}` に対応。 |
| `items` | 手動POI定義。各要素には `id` と、`distance_m` または `lat`/`lon` が必要です。 |

GPX WPTソースは `label_field` に `name`（デフォルト）、`desc`、`cmt` を指定できます。選択したフィールドが空なら `<name>` へフォールバックします。WPTがルート順で、往復などの近接区間を識別する必要がある場合は `match_order` を `true` にします。`features.next_poi` が有効な場合、`sources`, `waypoint_types`, `name_patterns` の絞り込みは次POI計算とoverlayのPOI描画で共用します。マーカーは `icon` PNG、`emoji`、白丸の優先順です。手動POIでは `label`, `emoji`, `icon`, `icon_size`, `distance_m`, `lat`/`lon` を指定できますが、絵文字表示は設定フォントに依存します。POIはFIT由来DataFrameには入れず、overlayへ別データとして渡します。

## 数値表示とグラフの列指定

`metric` と `graph` は、FIT由来の数値列と登録済みルート特徴量を指定できます。

例:

```json
{
  "type": "metric",
  "column": "heart_rate",
  "value_format": "{value:.0f}"
}
```

```json
{
  "type": "graph",
  "column": "power",
  "value_format": "{value:.0f} W"
}
```

単位変換には `multiplier` を使います。

- 速度を m/s から km/h にする: `"multiplier": 3.6`
- 距離を m から km にする: `"multiplier": 0.001`

よく使うFIT列には、`speed`, `distance`, `altitude`, `heart_rate`, `cadence`, `power`, `temperature` などがあります。派生FIT列の `route_progress_m`, `route_altitude_m`, `route_margin_seconds`, `grade_percent`, `route_grade_percent` も表示・グラフ化できます。距離インデックスのルート特徴量である `traffic_signal_count_per_km` はFIT DataFrameへ格納せず、同じ `column` インターフェースで参照できます。

`place_name` のような文字列特徴量は `text` overlay で表示します。

```json
{
  "type": "text",
  "column": "place_name",
  "empty_text": "-"
}
```

グラフ上のPOIはGPXルート距離を基準にします。X軸が経過時間や `distance` の場合は、`route_progress_m` が最も近いFIT行を探し、その行の時刻またはX軸列の値へ変換して表示します。

POIをGPX予定ルート距離に直接合わせて表示するグラフでは、X軸に `route_progress_m` を使います。

```json
{
  "type": "graph",
  "engine": "matplotlib_strip",
  "viewport_mode": "overview",
  "x_column": "route_progress_m",
  "x_multiplier": 0.001,
  "column": "traffic_signal_count_per_km",
  "show_poi": true,
  "poi_icon_size": [20, 20]
}
```

共通POIはGPXウェイポイントと手動定義を組み合わせられます。

```json
"points_of_interest": {
  "enabled": true,
  "sources": [
    {
      "type": "gpx_wpt",
      "gpx_path": "route.gpx",
      "emoji": "📍"
    }
  ],
  "items": [
    {
      "id": "pc2",
      "label": "PC2",
      "icon": "assets/pc.png",
      "icon_size": [28, 28],
      "distance_m": 87000
    }
  ]
}
```

## 信号グラフ

信号特徴量は任意機能で、以下の設定で有効化します。

```json
"features": {
  "traffic_signals": {
    "enabled": true,
    "route_source": "gpx",
    "gpx_path": "route.gpx",
    "bucket_distance_m": 1000,
    "signal_match_threshold_m": 50,
    "column": "traffic_signal_count_per_km"
  }
}
```

処理内容:

- Overpassからルートbbox内の `highway=traffic_signals` を取得
- 結果を `cache/osm_features` にキャッシュ
- ルートから `signal_match_threshold_m` 以内の信号だけ採用
- `bucket_distance_m` ごとに信号ノード数を単純集計
- `traffic_signal_count_per_km` をルート距離インデックスの特徴量プロファイルへ格納
- 現在値とJSON出力はFITの `route_progress_m` から対応する値を引き、overviewグラフはFITが途中で終了してもGPX全区間のプロファイルを描画

`features.traffic_signals.enabled` が無効な状態で `traffic_signal_count_per_km` を参照するoverlayがある場合、設定読み込み時に明示的なエラーになります。

## 地名表示

地名特徴量は任意機能で、`features.place_names` で有効化します。ローカルOSM `.osm.pbf` ファイルから行政境界を読み、境界インデックスを `cache/osm_features` にキャッシュし、`place_name` などの文字列列をオーバーレイ用DataFrameに追加します。

```json
"features": {
  "place_names": {
    "enabled": true,
    "source": "osm_pbf",
    "route_source": "gpx",
    "gpx_path": "route.gpx",
    "pbf_path": "data/osm/japan-latest.osm.pbf",
    "admin_levels": [4, 7],
    "column": "place_name"
  }
}
```

生成された列は `text` overlay で表示します。長距離ルートでは、境界キャッシュを先に作っておくと動画生成時の再構築を避けられます。

```bash
python build_place_cache.py --config overlay_config.json
```

## サンプル素材

`icon.png`, `icon_north.png`, `poi_pin.png`, `time_background.png` などの
画像素材は、公開リポジトリには含めない方針です。サンプル設定ではこれらの
ファイル名をプレースホルダーとして参照しています。ローカルに自分のPNG/JPG
素材を置くか、設定を単色背景や地図の円マーカーに変更してください。

## 開発時チェック

基本的な構文・設定チェック:

```bash
python -m compileall -q fit_overlay fit2mp4.py build_place_cache.py
python -m json.tool overlay_config.example.json >/dev/null
```

## JSON テーマとグラフ描画

動画設定のルートで `"style_path": "themes/default.json"` を指定すると、複数のイベントで外観を共有できます。桜色のテーマには `themes/sora.json` を使用します。外部ファイルを使わない場合は同じ内容を動画設定の `styles` に置きます。画像・フォントの相対パスは、その値を書いたファイルのディレクトリが基準です。動画生成開始時の設定と素材を全ワーカーで使い、次の実行で変更を読み込みます。

外部テーマにイベントの `styles` を重ね、共通の背景・文字、種類別の `default`、名前付き `style`、その場所の `style_overrides` の順で解決します。系列はさらに名前付きスタイルの線・面だけを継承して個別に上書きできます。オブジェクトは項目単位、配列は全体を置換します。省略は継承、任意項目の `null` は解除です。`false`、0、空配列は明示値です。

| オーバーレイ | 名前付きスタイルの場所 |
|---|---|
| グラフ | `graph` |
| 地図 | `map` |
| メトリクス | `metric` |
| テキスト・時刻 | `text_overlay`・`time`。共通文字設定は `text` |
| POI | `poi`。ソース・個別項目の `style` から参照 |

地図・グラフの `poi_icon_size` は、その表示先で画像のサイズを上書きします。GPXウェイポイントに個別の外観を指定する場合は、`points_of_interest.items` で既存の生成ID（例 `gpx_wpt_1_1`）を指定できます。プログラムの既定値、`poi.default`、ソースのスタイル・明示値、個別項目のスタイル・明示値の順で適用します。

### 従来の設定を移行する

1. グラフ単位の `style_path` にある Matplotlib 設定をテーマの `graph.<名前>.rc_params` に移します。外観に関するJSON互換の rcParams を指定できます。オーバーレイには `"style": "<名前>"` を指定します。
2. `line_color` と `line_thickness` は `line.color` と `line.width`、`current_marker_color` は `current_marker.color` に移します。従来実際に描画されていた線色・太さを採用してください。線幅・フォントサイズは Matplotlib のポイント、現在位置マーカーの半径・太さ、アイコンサイズ、余白はピクセルです。
3. グラフ単位の旧 `style_path` を取り除いてから、ルートでテーマを参照します。旧 `.mplstyle` 単独での読み込みは移行期間中利用できます。旧形式の明示値は外部テーマに優先し、`style_overrides` と競合すると後者が優先されます。警告に示された旧項目を削除するとテーマの値が反映されます。

### 面塗り・色分け

`fill.enabled` を有効にし、`type` で `solid` または `gradient` を選びます。`baseline` は変換後の数値または表示下端の `"y_min"`（既定）です。数値基準は表示範囲外でも保持します。`baseline_alpha` から `peak_alpha` まで、基準値の上下それぞれでY方向に線形に変化します。複数系列は配列の末尾が手前です。`reveal` は走行済み区間の表示範囲を制御します。

| `fill.color_mode` | 色の判定 |
|---|---|
| `fixed` | 面の `color`。省略時は系列の線色 |
| `sign` | 基準値を境に `positive_color` と `negative_color` を使用 |
| `value` | 単位変換後のY値 |
| `column` | 系列またはグラフの `color_column` に `color_multiplier`（既定1）を掛けた値 |
| `slope` | データ座標で計算した傾きに `slope_multiplier` を掛けた値 |

`column`、`slope`、`value` は昇順の `color_boundaries` と、境界数より1色多い `colors` を使います。境界値は上側の色です。`fill.apply_to_line` は線にも同じ配色を適用し、面を無効にして線だけを色分けすることもできます。

`color_interpolation` はグラフの補間方法を継承し、`linear` または `previous` に上書きできます。時間軸の補間は `max_interpolation_gap_seconds` の範囲内です。X・Yが欠ける区間では線・面を分断します。色列だけが欠ける場合は形を維持し、面は `fill.color` または線色、線は線色を使います。GPX系列の `route_grade_percent` は予定ルートの距離・高度から計算します。

`slope_window` は変換後のX単位です。各観測点を中心とする窓の両端でYを線形補間し、差分を実際の窓幅で割ります。系列端では窓を縮め、省略時は隣接観測点から数値微分します。欠損・重複X・Xの逆行で計算区間を分割します。距離km・高度mなら `slope_multiplier: 0.1` で勾配%になります。

### サンプル画像

[12種類の描画例](examples/graph-styles/)は合成した走行データと予定ルートを使います。リポジトリのルートで次のコマンドを実行すると、同じディレクトリにPNGを再生成できます。

```sh
PYTHONPATH=. python examples/graph-styles/render.py
```

[単一ファイルの設定](examples/graph-styles/standalone.json)、[テーマを使う設定](examples/graph-styles/gallery.json)、[イベント固有の上書き](examples/graph-styles/override.json)を比較できます。

距離軸の `follow` グラフにGPX系列がある場合、Y軸の自動範囲は動画ごとに決まります。走行中のルート進捗と表示窓から、画面に入る全距離区間（後方・先読みを含む）の標高を使います。FIT系列を重ねると、その区間の両系列が収まります。この範囲と `fill.baseline: "y_min"` の基準は動画内で固定されます。`y_min`・`y_max` を指定した側は指定値を使い、`overview` では引き続き全体を表示します。

## GUIでの配置編集（試作）

プロジェクトのフォルダーで次を実行し、既存の設定JSONを開きます。

```bash
uv run --locked --extra gui python fit2mp4_gui.py
```

「素材・出力先」で素材フォルダー、FITファイル、出力フォルダーを選べます。
動画・静止画を選び、中央のキャンバスで部品をドラッグします。右下のハンドルで
サイズを変えられます。「グリッドに吸着」をオンにすると格子が表示され、移動では左上、
サイズ変更では右下が格子に揃います。間隔は基準解像度のピクセル単位で変更できます（初期値16 px）。
部品を選んで「部品の属性を編集」を開くと、「かんたん設定」で表示内容、色、配置を変更できます。
たとえば数値表示や単一のグラフで「データと単位」を「速度（km/h）」にすると、速度の倍率と表示書式が一緒に切り替わります。
グラフの線色と線幅は線ごとに変更できます。「変更を反映」でまとめて適用し、メイン画面の「元に戻す」で取り消せます。

「詳細設定」では属性名で検索し、値の行をダブルクリックして編集できます。
グラフの「系列」を選ぶと「項目を追加」で系列を増やせます。個別指定した行は
「継承に戻す／削除」でテーマや既定値に戻せます。「詳細設定（JSON）」からも編集できます。
「保存」は元の
JSONを更新します。初期表示はサンプル値です。「実データを重ねる」にチェックを入れると、
選んだ素材と映像下のスライダーの時刻に合わせてFITの値を表示します。チェック欄の下にはFITの読み込み、地名の照合、フレームの描画など、現在の処理が表示されます。
「実データでプレビュー」は
選択した時点の画像を本番と同じ描画処理で生成します。「選択素材を試し出力」は
設定した出力先の `editor_trials/` に1本を書き出します。
