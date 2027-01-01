"""Common overlay settings expressed in the units shown on screen."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QScrollArea, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from .editor_choices import InlinePicker
from .text_draw import font_size_from_cv_scale


METRICS = {
    "速度（km/h）": ("speed", 3.6, "{value:.1f} km/h"),
    "速度（m/s）": ("speed", 1.0, "{value:.1f} m/s"),
    "標高（m）": ("altitude", 1.0, "{value:.0f} m"),
    "心拍数（bpm）": ("heart_rate", 1.0, "{value:.0f} bpm"),
    "ケイデンス（rpm）": ("cadence", 1.0, "{value:.0f} rpm"),
    "パワー（W）": ("power", 1.0, "{value:.0f} W"),
    "走行距離（km）": ("distance", 0.001, "{value:.2f} km"),
    "気温（℃）": ("temperature", 1.0, "{value:.0f} ℃"),
}


COLUMN_NAMES = {
    "route_altitude_m": "予定ルートの標高", "altitude": "走行時の標高",
    "place_name": "現在地の地名", "next_pc_name": "次のチェックポイント",
    "next_pc_distance_m": "次のチェックポイントまでの距離",
    "grade_percent": "勾配", "traffic_signal_count_per_km": "1 kmあたりの信号数",
    "route_margin_seconds": "貯金時間",
}


def data_label(column, multiplier):
    for label, (key, factor, _) in METRICS.items():
        if (key, factor) == (column, multiplier):
            return label
    return COLUMN_NAMES.get(column, column)


class BasicSettings(QScrollArea):
    def __init__(self, dialog):
        super().__init__()
        self.dialog = dialog
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setMinimumWidth(420)

    def load(self):
        panel = QWidget()
        self.layout_box = QVBoxLayout(panel)
        self.layout_box.setSpacing(14)
        config = self.dialog.effective
        self.group("表示内容")
        self.check("映像に表示する", ("enabled",), config.enabled)
        if config.type == "map":
            self.map_controls(config)
        elif config.type == "graph":
            self.graph_controls(config)
        elif config.type == "metric":
            self.metric_controls(config)
        elif config.type == "time":
            self.choice("日時の表示例", ("time_format",), config.time_format, {
                "2026/12/22  14:35:08": "%Y/%m/%d %H:%M:%S",
                "14:35:08": "%H:%M:%S", "14:35": "%H:%M", "2026/12/22": "%Y/%m/%d",
            })
            self.choice("タイムゾーン", ("timezone",), config.timezone,
                        {"日本時間": "Asia/Tokyo", "世界標準時": "UTC"})
        else:
            project = self.dialog.editor.processor.config
            columns = {}
            if project.place_names.enabled:
                columns["現在地の地名"] = project.place_names.column
            if project.next_poi.enabled:
                columns["次のチェックポイント"] = project.next_poi.name_column
            if columns:
                self.choice("表示する内容", ("column",), config.column, columns)
            else:
                self.text("表示するデータ列", ("column",), config.column)
        if config.type in ("metric", "text"):
            self.text("データがないとき", ("empty_text",), config.empty_text)
        if hasattr(config, "text"):
            self.group("文字")
            style = config.text
            self.color("文字色", ("text", "color"), style.color)
            self.number("文字サイズ", ("text", "font_size"),
                        style.font_size or font_size_from_cv_scale(style.font_scale), " px")
            self.number("文字の太さ", ("text", "thickness"), style.thickness)
        self.group("背景")
        if hasattr(config, "background_color") and not getattr(config, "background", None):
            self.color("背景色", ("background", "color"), config.background_color)
        self.opacity(config.background_alpha)
        self.group("配置とサイズ（幅と高さは偶数）")
        self.number("左端から", ("x",), config.x, " px", minimum=-100000)
        self.number("上端から", ("y",), config.y, " px", minimum=-100000)
        self.number("幅", ("width",), config.width, " px", minimum=2, step=2)
        self.number("高さ", ("height",), config.height, " px", minimum=2, step=2)
        self.layout_box.addStretch()
        self.setWidget(panel)
        self.verticalScrollBar().setValue(0)

    def group(self, title):
        group = QGroupBox(title)
        self.form = QFormLayout(group)
        self.form.setVerticalSpacing(10)
        self.form.setHorizontalSpacing(20)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.layout_box.addWidget(group)

    def check(self, label, path, value):
        box = QCheckBox(label)
        box.setChecked(value)
        box.toggled.connect(lambda checked: self.dialog.assign(path, checked))
        self.form.addRow(box)

    def number(self, label, path, value, suffix="", minimum=1, step=1):
        box = QDoubleSpinBox() if isinstance(step, float) else QSpinBox()
        box.setRange(minimum, max(100000, value))
        box.setSingleStep(step)
        box.setSuffix(suffix)
        box.setValue(value)
        box.setKeyboardTracking(False)
        box.valueChanged.connect(lambda number: self.dialog.assign(path, number))
        self.form.addRow(label, box)

    def text(self, label, path, value):
        entry = QLineEdit(value)
        def commit():
            if entry.isModified():
                self.dialog.assign(path, entry.text())
                entry.setModified(False)
        entry.editingFinished.connect(commit)
        self.form.addRow(label, entry)

    def choice(self, label, path, value, choices):
        picker = InlinePicker(label, overlay=True)
        values = list(choices.values())
        labels = list(choices)
        if value not in values:
            values.append(value)
            labels.append(f"現在の設定（{value}）")
        picker.set_items(labels, values.index(value))
        picker.changed.connect(lambda index: self.dialog.assign(path, values[index]))
        self.form.addRow(label, picker)

    def color(self, label, path, value):
        button = QPushButton()
        button.setAutoDefault(False)
        def display(color):
            button.setText(color.name().upper())
            foreground = "#111111" if color.lightness() > 135 else "#ffffff"
            button.setStyleSheet(f"background-color: {color.name()}; color: {foreground}; padding: 5px;")
        def choose():
            color = QColorDialog.getColor(QColor(button.text()), self, label)
            if color.isValid():
                self.dialog.assign(path, list(color.getRgb()[:3]))
                display(color)
        display(QColor(*value))
        button.clicked.connect(choose)
        self.form.addRow(label, button)

    def opacity(self, alpha):
        row = QHBoxLayout()
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setAccessibleName("背景の不透明度")
        slider.setRange(0, 100)
        slider.setValue(round(alpha * 100))
        slider.setTracking(False)
        percent = QLabel(f"{slider.value()}%")
        slider.sliderMoved.connect(lambda v: percent.setText(f"{v}%"))
        slider.valueChanged.connect(lambda v: percent.setText(f"{v}%"))
        slider.valueChanged.connect(lambda v: self.dialog.assign(("background", "alpha"), v / 100))
        row.setSpacing(10)
        row.addWidget(QLabel("透明"))
        row.addWidget(slider)
        row.addWidget(QLabel("不透明"))
        row.addWidget(percent)
        self.form.addRow("不透明度", row)

    def metric_controls(self, config):
        picker = InlinePicker("表示するデータと単位", overlay=True)
        presets = list(METRICS.values())
        labels = list(METRICS)
        current = (config.column, config.multiplier, config.value_format)
        if current not in presets:
            presets.append(current)
            labels.append(data_label(config.column, config.multiplier) + " ・ 現在の書式")
        picker.set_items(labels, presets.index(current))
        example = QLabel()
        example.setTextFormat(Qt.TextFormat.PlainText)
        def show_example(pattern):
            try:
                sample = "+00:15" if pattern == "duration_margin" else pattern.format(value=24.5, duration_margin="+00:15")
            except (ValueError, KeyError, IndexError, AttributeError, TypeError):
                sample = pattern
            example.setText("表示例　" + sample)
        def select(index):
            column, multiplier, pattern = presets[index]
            for key, value in (("column", column), ("multiplier", multiplier), ("value_format", pattern)):
                self.dialog.assign((key,), value)
            show_example(pattern)
        show_example(config.value_format)
        picker.changed.connect(select)
        self.form.addRow("データと単位", picker)
        self.form.addRow("", example)

    def graph_controls(self, config):
        self.choice("表示範囲", ("viewport_mode",), config.viewport_mode,
                    {"現在位置に追従": "follow", "全体を表示": "overview"})
        self.check("縦軸・横軸を表示", ("show_axes",), config.show_axes)
        self.check("現在値を表示", ("show_value",), config.show_value)
        self.check("現在位置に印を付ける", ("show_current_marker",), config.show_current_marker)
        if not config.series:
            self.metric_controls(config)
        for index, series in enumerate(config.series or (config,)):
            prefix = ("series", index) if config.series else ()
            title = "グラフの線"
            if prefix:
                title = f"線 {index + 1}　{data_label(series.column, series.multiplier)}（{series.source.upper()}）"
            self.group(title)
            if prefix and series.column == "speed":
                self.choice("速度の単位", (*prefix, "multiplier"), series.multiplier,
                            {"時速（km/h）": 3.6, "秒速（m/s）": 1.0})
            self.color("線色", (*prefix, "line", "color"), series.line_color)
            self.number("線幅", (*prefix, "line", "width"), series.line_thickness, " pt", 0.01, 0.5)

    def map_controls(self, config):
        self.choice("表示範囲", ("viewport_mode",), config.viewport_mode,
                    {"現在地に追従": "follow", "ルート全体": "route_overview"})
        self.choice("地図の種類", ("tile_source",), config.tile_source,
                    {"道路地図": "osm", "航空写真": "gsi_photo"})
        self.number("地図のズーム", ("tile_zoom",), config.tile_zoom)
        self.number("表示する距離", ("display_size_m",), config.display_size_m, " m", 0.01, 10.0)
        self.group("ルートと走行軌跡")
        route = QPushButton(config.gpx_path.name if config.gpx_path else "GPXファイルを選択…")
        route.setAutoDefault(False)
        def choose_route():
            path, _ = QFileDialog.getOpenFileName(self, "予定ルート", str(self.dialog.editor.path.parent),
                                                  "GPX (*.gpx *.GPX)")
            if path:
                self.dialog.assign(("gpx_path",), path)
                route.setText(Path(path).name)
        route.clicked.connect(choose_route)
        self.form.addRow("予定ルート", route)
        self.check("予定ルートを表示（GPX）", ("show_route",), config.show_route)
        self.color("予定ルートの色", ("route_color",), config.route_color)
        self.check("走った軌跡を表示", ("show_track",), config.show_track)
        self.color("走行軌跡の色", ("track_color",), config.track_color)
        self.check("登録した地点を表示", ("show_poi",), config.show_poi)
