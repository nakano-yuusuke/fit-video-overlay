"""Structured editing of one overlay, with defaults supplied by the CLI configuration."""
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
import json

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QInputDialog,
    QLabel, QLineEdit, QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QTabWidget, QWidget,
)

from .basic_settings import BasicSettings
from .editor_choices import choose_item
from .config import GraphSeriesConfig, parse_processor_config
from .styles import GRAPH_LEGACY, GRAPH_RC, STYLE_KEYS


MISSING = object()
LEGACY = {**GRAPH_LEGACY, "background_color": ("background", "color"),
          "background_alpha": ("background", "alpha")}
LINE_OPTIONS = {"linestyle": "style", "alpha": "alpha", "solid_capstyle": "capstyle",
                "solid_joinstyle": "joinstyle"}
LABEL = {
    "id": "部品ID", "type": "種類", "enabled": "有効", "width": "幅", "height": "高さ",
    "column": "データ列", "multiplier": "倍率", "series": "系列", "style": "スタイル",
    "refresh_rate_hz": "更新頻度 (Hz)", "value_format": "表示書式", "empty_text": "欠損時の表示",
    "viewport_mode": "表示範囲", "background": "背景", "line": "線", "color": "色",
    "fill": "塗りつぶし", "text": "テキスト", "font_size": "フォントサイズ",
    "font_path": "フォントファイル", "position": "位置", "axes": "軸", "grid": "目盛線",
    "tile_zoom": "地図ズーム", "icon": "現在地アイコン", "tile_source": "地図ソース",
    "directional_icons": "方向別アイコン", "show_route": "ルートを表示",
    "route_color": "ルートの色", "track_color": "軌跡の色", "show_track": "軌跡を表示",
    "x": "横位置 (x)", "y": "縦位置 (y)", "alpha": "不透明度",
    "color_column": "色分けのデータ列", "color_multiplier": "色分けの倍率",
    "interpolation": "補間方式", "color_interpolation": "色の補間方式",
    "max_interpolation_gap_seconds": "補間する最大間隔（秒）", "text_color": "文字色",
    "time_format": "日時の表示書式", "timezone": "タイムゾーン",
    "font_scale": "文字の倍率", "thickness": "太さ", "font": "フォント",
    "family": "フォント名", "size": "サイズ", "path": "ファイル",
    "positive_color": "正の値の色", "negative_color": "負の値の色",
    "show_value": "現在値を表示", "show_axes": "軸を表示", "padding": "余白",
    "window_seconds": "表示する時間幅（秒）", "sample_interval_seconds": "サンプル間隔（秒）",
    "follow_anchor_ratio": "追従時の現在位置の割合", "x_column": "横軸のデータ列",
    "x_domain": "横軸の範囲", "x_multiplier": "横軸の倍率", "x_value_format": "横軸の表示書式",
    "show_x_axis_labels": "横軸のラベルを表示", "x_axis_nbins": "横軸の目盛り数",
    "axes_layer_order": "軸の重なり順", "plot": "描画領域", "ticks": "目盛り",
    "show_current_marker": "現在位置のマーカーを表示", "current_marker": "現在位置のマーカー",
    "radius": "半径", "source": "データソース", "reveal": "系列の表示範囲",
    "show_future_series": "現在位置より先の系列を表示", "show_future_poi": "先の地点を表示",
    "show_poi": "地点を表示", "poi_text": "地点名の文字", "poi_icon_size": "地点アイコンのサイズ",
    "poi_position": "地点の表示位置", "poi_match_threshold_m": "地点の照合距離（m）",
    "display_size_m": "表示範囲（m）", "track_margin_m": "軌跡の余白（m）",
    "gpx_path": "GPXファイル", "cache_dir": "キャッシュフォルダー",
    "icon_size": "アイコンのサイズ", "use_icon": "アイコンを使用", "circle_radius": "現在地の半径",
    "route_thickness": "ルートの線幅", "track_thickness": "軌跡の線幅",
    "north": "北", "east": "東", "south": "南", "west": "西",
    "baseline": "塗りつぶしの基準値", "color_boundaries": "色分けの境界値",
    "colors": "色の一覧", "color_mode": "色分けの方式", "apply_to_line": "線にも適用",
    "line_draw_style": "線の描画方式", "style_path": "スタイルファイル",
    "y_min": "縦軸の最小値", "y_max": "縦軸の最大値", "value_text": "値の文字",
}
CHOICES = {
    "interpolation": ["linear", "previous"], "color_interpolation": ["linear", "previous"],
    "line_draw_style": ["auto", "linear", "steps-post"], "axes_layer_order": ["front", "behind"],
    "poi_position": ["top", "bottom"], "source": ["fit", "gpx"], "reveal": ["all", "past"],
    "x_domain": ["data", "route"], "tile_source": ["osm", "gsi_photo"],
    "engine": ["matplotlib_strip"], "plot_type": ["line"],
    "color_mode": ["fixed", "column", "sign", "slope", "value"],
}
NUMBERS = {"alpha": float, "baseline_alpha": float, "peak_alpha": float,
           "slope_window": float, "slope_multiplier": float, "font_size": int, "y_min": float, "y_max": float, "window_seconds": float,
           "sample_interval_seconds": float, "strip_pixels_per_second": float, "track_margin_m": float}
FILL = dict(enabled=False, type="solid", baseline="y_min", color=None, alpha=None,
            baseline_alpha=None, peak_alpha=None, color_mode="fixed", colors=[],
            color_boundaries=[], apply_to_line=False, slope_window=None, slope_multiplier=None,
            positive_color=None, negative_color=None)
VECTOR = {"padding": 4, "position": 2, "icon_size": 2, "poi_icon_size": 2}
PATH_KEYS = {"path", "font_path", "icon", "gpx_path", "style_path", "cache_dir",
             "north", "south", "east", "west"}


def style_keys(kind):
    if kind == "series":
        return {"line", "fill"}
    return STYLE_KEYS["text_overlay" if kind == "text" else kind]


def field_values(effective, kind):
    """Map typed, resolved CLI fields back to the editable JSON vocabulary."""
    values = asdict(effective)
    values["style"] = None
    if kind in ("graph", "series"):
        for old, (group, prop) in GRAPH_LEGACY.items():
            if old in values:
                values.setdefault(group, {})[prop] = values.pop(old)
        options = values["line_options"]
        for option, prop in LINE_OPTIONS.items():
            values["line"][prop] = options.get(option)
        values["fill"] = {**FILL, **values["fill"]}
        if kind == "graph":
            values["value_text"].setdefault("font_path", None)
            for group, props in GRAPH_RC.items():
                values[group] = {prop: values["rc_params"].get(keys[0]) for prop, keys in props.items()}
            values["series"] = []
    if kind != "series":
        path = values.get("background")
        values["background"] = {"type": "image" if path else "solid", "path": path,
                                "color": values.pop("background_color", None),
                                "alpha": values.pop("background_alpha")}
    if kind == "map":
        values["directional_icons"] = values["directional_icons"] or dict.fromkeys(("north", "east", "south", "west"))
    return values


def read(root, path, default=MISSING):
    for key in path:
        try:
            root = root[key]
        except (KeyError, IndexError, TypeError):
            return default
    return root


def write(root, path, value):
    parent = root
    trail = []
    for key in path[:-1]:
        child = read(parent, [key])
        if not isinstance(child, (dict, list)):
            if value is MISSING:
                return
            child = {}
            if key == "background" and isinstance(parent.get(key), str):
                child = {"type": "image", "path": parent[key]}
            parent[key] = child
        trail.append((parent, key))
        parent = child
    key = path[-1]
    if value is MISSING:
        if isinstance(parent, list):
            del parent[key]
        else:
            parent.pop(key, None)
        for owner, field in reversed(trail):
            if isinstance(owner, dict) and owner[field] == {}:
                del owner[field]
    else:
        parent[key] = value


def locations(kind, path):
    """Lookup precedence also defines where a new override is saved."""
    paths = []
    if path[0] in style_keys(kind):
        paths.append(("style_overrides", *path))
    paths.append(tuple(path))
    for key, target in LEGACY.items():
        if target == tuple(path) and (key.startswith("background_") or kind in ("graph", "series")):
            paths.append((key,))
    return paths


class AttributeDialog(QDialog):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.row = deepcopy(editor.layers()[editor.index])
        self.effective = editor.processor.config.overlays[editor.index]
        self.kind = self.row["type"]
        namespace = "text_overlay" if self.kind == "text" else self.kind
        theme = editor.document.get("style_path")
        external = json.loads((editor.path.parent / theme).read_text(encoding="utf-8")) if theme else {}
        self.named_styles = sorted(set(external.get(namespace, {})) |
                                   set(editor.document.get("styles", {}).get(namespace, {})))
        self.setWindowTitle(f"部品の属性 — {self.row['id']}")
        self.resize(760, 640)
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.basic = BasicSettings(self)
        self.tabs.addTab(self.basic, "かんたん設定")
        advanced = QWidget()
        self.tabs.addTab(advanced, "詳細設定")
        details = QVBoxLayout(advanced)
        self.search = QLineEdit()
        self.search.setPlaceholderText("属性名で検索（日本語・設定キー）")
        details.addWidget(self.search)
        self.tree = QTreeWidget()
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.setHeaderLabels(["属性", "値", "設定元"])
        self.tree.setColumnWidth(0, 275)
        self.tree.setColumnWidth(1, 280)
        details.addWidget(self.tree)
        self.search.textChanged.connect(self.filter_tree)
        self.validation = QLabel()
        self.validation.setWordWrap(True)
        self.validation.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.validation)
        actions = QHBoxLayout()
        details.addLayout(actions)
        self.actions = {}
        for title, callback in [("値を編集", self.edit), ("項目を追加", self.add),
                                ("継承に戻す／削除", self.remove), ("null を指定", self.clear_value)]:
            button = QPushButton(title)
            button.clicked.connect(lambda checked=False, fn=callback: self.guard(fn))
            actions.addWidget(button)
            self.actions[callback] = button
        self.tree.currentItemChanged.connect(self.update_actions)
        self.tree.itemDoubleClicked.connect(lambda *_: self.guard(self.edit))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("変更を反映")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("キャンセル")
        buttons.accepted.connect(lambda: self.guard(self.apply))
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.refresh()
        self.basic.load()
        self.tabs.currentChanged.connect(self.change_tab)

    def change_tab(self, index):
        if index == 0:
            self.basic.load()
        else:
            self.refresh()

    def update_actions(self, item, previous=None):
        path = item.path if item else ()
        key = path[-1] if path else None
        required = {("type",), ("id",), ("x",), ("y",), ("width",), ("height",)}
        self.actions[self.edit].setEnabled(bool(item) and path != ("type",))
        self.actions[self.add].setEnabled(bool(item) and (path == ("series",) or
            key in {"rc_params", "line_options"} or
            isinstance(item.value, list) and key not in VECTOR and not self.is_color(path)))
        self.actions[self.remove].setEnabled(bool(item) and path not in required and
                                              self.current(path) is not MISSING)
        self.actions[self.clear_value].setEnabled(bool(item) and path not in required and
            path[:1] != ("type",) and not isinstance(key, int) and key not in {"series", "style_overrides"})

    def guard(self, fn):
        try:
            fn()
        except (ValueError, TypeError, OSError, KeyError) as exc:
            QMessageBox.warning(self, "属性を確認してください", str(exc))

    def apply(self):
        if self.row != self.editor.layers()[self.editor.index]:
            doc = deepcopy(self.editor.document)
            doc["overlays"][self.editor.index] = self.row
            self.editor.update_document(doc)
        self.accept()

    def refresh(self, selected=None):
        expanded = {path for path, item in getattr(self, "nodes", {}).items() if item.isExpanded()}
        self.tree.clear()
        self.nodes = {}
        self.populate(self.tree.invisibleRootItem(), (), field_values(self.effective, self.kind))
        for path in expanded:
            if path in self.nodes:
                self.nodes[path].setExpanded(True)
        if selected in self.nodes:
            self.tree.setCurrentItem(self.nodes[selected])

        self.filter_tree(self.search.text())
        self.update_actions(self.tree.currentItem())

    def filter_tree(self, query):
        needle = query.strip().casefold()
        for path, item in reversed(self.nodes.items()):
            name = (item.text(0) + " " + ".".join(map(str, path))).casefold()
            visible_child = any(not item.child(i).isHidden() for i in range(item.childCount()))
            item.setHidden(bool(needle) and needle not in name and not visible_child)
            if needle and visible_child:
                item.setExpanded(True)

    def context(self, path):
        if len(path) >= 3 and path[0] == "series":
            return self.row["series"][path[1]], "series", path[2:]
        return self.row, self.kind, path

    def current(self, path):
        root, kind, keys = self.context(path)
        if keys == ("background", "path") and isinstance(root.get("background"), str):
            override = read(root, ("style_overrides", "background", "path"))
            return root["background"] if override is MISSING else override
        for candidate in locations(kind, keys):
            value = read(root, candidate)
            if value is not MISSING:
                return value
        return MISSING

    def populate(self, parent, prefix, values):
        for key, default in values.items():
            path = (*prefix, key)
            raw = self.current(path)
            value = default if raw is MISSING else raw
            item = QTreeWidgetItem(parent)
            self.nodes[path] = item
            item.path = path
            item.default = default
            item.value = value
            label = LABEL.get(key, str(key))
            if prefix[-1:] == ("line",):
                label = {"color": "線色", "width": "線幅"}.get(key, label)
            item.setText(0, label)
            item.setToolTip(0, ".".join(map(str, path)))
            item.setText(2, "継承／既定" if raw is MISSING else "個別指定")
            if path == ("series",):
                for index, entry in enumerate(value or []):
                    child = QTreeWidgetItem(item, [f"系列 {index + 1}", entry.get("column", "")])
                    child.path = (*path, index)
                    child.value = entry
                    self.nodes[child.path] = child
                    series = self.effective.series
                    resolved = series[index] if index < len(series) else GraphSeriesConfig()
                    self.populate(child, child.path, field_values(resolved, "series"))
            elif isinstance(default, dict) or isinstance(value, dict):
                fields = dict(default) if isinstance(default, dict) else {}
                if isinstance(value, dict):
                    for prop in value:
                        fields.setdefault(prop, value[prop])
                self.populate(item, path, fields)
                if key == "background" and isinstance(value, str):
                    self.nodes[(*path, "path")].setText(1, value)
            elif isinstance(value, list) and key not in VECTOR and not self.is_color(path):
                self.populate(item, path, dict(enumerate(value)))
            else:
                item.setText(1, "—" if value is None else str(value))

    @staticmethod
    def is_color(path):
        key = str(path[-1])
        return key == "color" or key.endswith("_color") or "colors" in path and isinstance(path[-1], int)

    def assign(self, path, value):
        # Editing one entry of an inherited array creates a local copy of that array.
        for index, part in enumerate(path):
            if isinstance(part, int) and path[:index] != ("series",):
                container = path[:index]
                array = list(deepcopy(self.nodes[container].value))
                write(array, path[index:], value)
                return self.assign(container, array)
        root, kind, keys = self.context(path)
        if keys[:1] == ("background",) and len(keys) > 1 and isinstance(root.get("background"), str):
            root["background"] = {"type": "image", "path": root["background"]}
        candidates = locations(kind, keys)
        # Update an existing representation or write a canonical override.
        target = candidates[0]
        if keys[0] not in style_keys(kind):
            target = next((p for p in candidates if read(root, p) is not MISSING), target)
        if value is MISSING:
            for candidate in candidates:
                if read(root, candidate) is not MISSING:
                    write(root, candidate, value)
        else:
            write(root, target, value)
            for candidate in candidates[1:]:
                if candidate != target and read(root, candidate) is not MISSING:
                    write(root, candidate, MISSING)
        if self.row.get("series") == []:
            self.row.pop("series")
        doc = dict(self.editor.document, overlays=list(self.editor.layers()))
        doc["overlays"][self.editor.index] = self.row
        try:
            self.effective = parse_processor_config(doc, self.editor.path.parent).overlays[self.editor.index]
            self.validation.clear()
        except (ValueError, TypeError, KeyError, OSError) as exc:
            # Multi-field settings (for example four directional icons) can be
            # incomplete until the final field has been entered.
            self.validation.setText(str(exc))
        if self.tabs.currentIndex() == 1:
            self.refresh(path)

    def edit(self):
        item = self.tree.currentItem()
        if not item:
            return
        path, value = item.path, item.value
        key = path[-1]
        if (key == "series" or isinstance(value, dict) or item.childCount() or
                isinstance(value, list) and key not in VECTOR and not self.is_color(path)):
            item.setExpanded(not item.isExpanded())
            return
        if path == ("type",):
            return
        choices = CHOICES.get(key)
        if key == "style" and (len(path) == 1 or path[0] == "series" and len(path) == 3):
            choices = self.named_styles
        if key == "viewport_mode":
            choices = ["follow", "overview" if self.kind == "graph" else "route_overview"]
        if key == "type" and len(path) > 1:
            choices = ["image", "solid"] if path[-2] == "background" else ["solid", "gradient"]
        if key == "enabled" or isinstance(value, bool) or isinstance(item.default, bool):
            choices = ["有効", "無効"]
            name, ok = choose_item(self, "値を編集", item.text(0), choices, int(value is False), False)
            if ok:
                self.assign(path, name == "有効")
        elif key != "baseline" and (key in NUMBERS or isinstance(item.default, (float, int))):
            cast = NUMBERS.get(key, type(item.default))
            if cast is int:
                number, ok = QInputDialog.getInt(self, "値を編集", item.text(0), int(value or 0),
                                                 -2147483647, 2147483647)
            else:
                number, ok = QInputDialog.getDouble(self, "値を編集", item.text(0), float(value or 0),
                                                    -1e100, 1e100, 10)
            if ok:
                self.assign(path, number)
        elif choices:
            name, ok = choose_item(self, "値を編集", item.text(0), choices,
                                             choices.index(value) if value in choices else 0, False)
            if ok:
                self.assign(path, name)
        elif self.is_color(path):
            if isinstance(value, (list, tuple)):
                color = QColor.fromRgbF(*value) if any(isinstance(v, float) for v in value) else QColor(*value)
            else:
                color = QColor(value or "white")
            chosen = QColorDialog.getColor(color, self)
            if chosen.isValid():
                self.assign(path, list(chosen.getRgb()[:3]))
        elif key in ("column", "x_column", "color_column"):
            options = list(dict.fromkeys([str(value or ""), "speed", "altitude", "heart_rate",
                                          "cadence", "power", "distance", "route_progress_m"]))
            chosen, ok = choose_item(self, "データ列", item.text(0), options, 0, True)
            if ok:
                self.assign(path, chosen)
        elif key in PATH_KEYS:
            start = str(self.editor.path.parent / str(value or ""))
            chosen = (QFileDialog.getExistingDirectory(self, item.text(0), start) if key == "cache_dir"
                      else QFileDialog.getOpenFileName(self, item.text(0), start)[0])
            if chosen:
                file = Path(chosen)
                base = self.editor.path.parent
                self.assign(path, file.relative_to(base).as_posix() if file.is_relative_to(base) else str(file))
        else:
            initial = "" if value is None else str(value)
            if key in VECTOR and value is not None:
                initial = ", ".join(map(str, value))
            text, ok = QInputDialog.getText(self, "値を編集", item.text(0), text=initial)
            if not ok:
                return
            if key in VECTOR:
                result = [int(part.strip()) for part in text.split(",")]
                if len(result) != VECTOR[key]:
                    raise ValueError(f"{VECTOR[key]}個の整数をカンマで区切ってください")
            elif key == "baseline":
                result = text if text == "y_min" else float(text)
            else:
                result = text
            self.assign(path, result)

    def add(self):
        item = self.tree.currentItem()
        if not item:
            return
        path, value = item.path, item.value
        if path == ("series",):
            entries = list(value or [])
            entries.append({"column": self.row.get("column") or "speed"})
            self.assign(path, entries)
        elif isinstance(value, list) and path[-1] not in VECTOR and not self.is_color(path):
            if path[-1] == "colors":
                default = [255, 255, 255]
            elif path[-1] == "color_boundaries":
                default = 0.0
            else:
                kind, ok = choose_item(self, "追加する値", "種類", ["文字列", "数値", "真偽値"], 0, False)
                if not ok:
                    return
                default = {"文字列": "", "数値": 0.0, "真偽値": False}[kind]
            self.assign(path, [*value, default])
        elif isinstance(value, dict) and path[-1] in {"rc_params", "line_options"}:
            key, ok = QInputDialog.getText(self, "項目を追加", "設定名")
            if not ok or not key or key in value:
                return
            options = ["文字列", "数値", "真偽値", "リスト"]
            kind, ok = choose_item(self, "値の種類", key, options, 0, False)
            if ok:
                self.assign((*path, key), ["", 0.0, False, []][options.index(kind)])
        else:
            return
        self.nodes[path].setExpanded(True)

    def remove(self):
        item = self.tree.currentItem()
        if item and item.path not in {("id",), ("type",), ("x",), ("y",), ("width",), ("height",)}:
            self.assign(item.path, MISSING)

    def clear_value(self):
        item = self.tree.currentItem()
        if item and item.path != ("type",):
            self.assign(item.path, None)
