"""Desktop editor for existing FIT overlay projects."""
from copy import deepcopy
import hashlib
import json
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path

import ffmpeg
import PySide6
from PySide6.QtCore import Qt, QLineF, QRectF, QProcess, QProcessEnvironment
from PySide6.QtGui import QColor, QImage, QPen, QPixmap, QPainter
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGraphicsItem, QGraphicsRectItem,
    QGraphicsScene, QGraphicsView, QInputDialog, QLabel,
    QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QSlider,
    QHBoxLayout, QProgressBar, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

from .editor_choices import InlinePicker, MediaPicker, choose_item
from .attribute_editor import AttributeDialog
from .config import load_processor_config
from .pipeline import OverlayVideoProcessor, VIDEO_SUFFIXES, IMAGE_SUFFIXES

# The Linux OpenCV wheel selects its bundled Qt platform plugin on import.
# The GUI must load the plugin matching the PySide6 runtime instead.
if sys.platform.startswith("linux") and "cv2" in os.environ.get("QT_QPA_PLATFORM_PLUGIN_PATH", ""):
    os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(Path(PySide6.__file__).parent / "Qt/plugins/platforms")

ROOT = Path(__file__).resolve().parent.parent


def snapshot(path, document):
    """Keep relative resource paths rooted at the original JSON directory."""
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".json",
                                     dir=path.parent, delete=False) as f:
        try:
            json.dump(document, f, ensure_ascii=False, indent=2)
            f.write("\n")
        except BaseException:
            f.close()
            Path(f.name).unlink(missing_ok=True)
            raise
    return Path(f.name)


class Layer(QGraphicsRectItem):
    def __init__(self, editor, index, overlay):
        super().__init__(0, 0, overlay.width, overlay.height)
        self.editor, self.index = editor, index
        self.name = overlay.id
        self.setPos(overlay.x, overlay.y)
        self.setZValue(index + 1)
        self.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsMovable |
                      QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.resizing = False
        pixels = editor.processor._layout_preview_layer(overlay)
        image = QImage(pixels.data, pixels.shape[1], pixels.shape[0], pixels.strides[0],
                       QImage.Format.Format_RGBA8888)
        self.pixmap = QPixmap.fromImage(image.copy())
        self.example = self.pixmap

    def paint(self, painter, option, widget=None):
        rect = self.rect()
        painter.drawPixmap(rect, self.pixmap, QRectF(self.pixmap.rect()))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#ffbe63" if self.isSelected() else "#a1d5e2"), 2))
        painter.drawRect(rect)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.name)
        painter.drawRect(self.handle())

    def handle(self):
        r = self.rect()
        size = min(24, r.width()/3, r.height()/3)
        return QRectF(r.right()-size, r.bottom()-size, size, size)

    def mousePressEvent(self, event):
        self.editor.select(self.index)
        self.resizing = self.handle().contains(event.pos())
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.resizing:
            step = self.editor.view.grid_step
            if step:
                def extent(origin, cursor):
                    edge = max(round(cursor / step), math.ceil((origin + 2) / step))
                    return edge * step - origin
                width = extent(self.x(), event.scenePos().x())
                height = extent(self.y(), event.scenePos().y())
            else:
                width = max(2, round(event.pos().x()))
                height = max(2, round(event.pos().y()))
            self.setRect(0, 0, width, height)
        else:
            super().mouseMoveEvent(event)
            step = self.editor.view.grid_step
            if step:
                self.setPos(round(self.x() / step) * step, round(self.y() / step) * step)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        geometry = dict(x=round(self.x()), y=round(self.y()),
                        width=round(self.rect().width()), height=round(self.rect().height()))
        layer = self.editor.layers()[self.index]
        if all(layer.get(key) == value for key, value in geometry.items()):
            return
        self.editor.remember()
        layer.update(geometry)
        self.editor.changed()
        self.editor.select(self.index)


class Canvas(QGraphicsView):
    grid_step = 0

    def drawForeground(self, painter, rect):
        super().drawForeground(painter, rect)
        area = rect.intersected(self.sceneRect())
        step = self.grid_step
        if not step or area.isEmpty():
            return
        pen = QPen(QColor(220, 235, 255, 100))
        pen.setCosmetic(True)
        painter.setPen(pen)
        for x in range(math.ceil(area.left() / step) * step, math.floor(area.right()) + 1, step):
            painter.drawLine(QLineF(x, area.top(), x, area.bottom()))
        for y in range(math.ceil(area.top() / step) * step, math.floor(area.bottom()) + 1, step):
            painter.drawLine(QLineF(area.left(), y, area.right(), y))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)


class Editor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.path = None
        self.document = {}
        self.undo_stack = []
        self.redo_stack = []
        self.dirty = False
        self.job = None
        self.frame_job = None
        self.live_job = None
        self.live_request = None
        self.live_pending = None
        self.index = None
        self.fps = 1
        self.resize(1280, 800)
        self.setWindowTitle("FIT Video Overlay")
        self.scene = QGraphicsScene(self)
        self.view = Canvas(self.scene)
        self.view.setBackgroundBrush(QColor("#202830"))
        self.view.setRenderHint(QPainter.RenderHint.Antialiasing)
        panel = QWidget()
        side = QVBoxLayout(panel)
        self.media = MediaPicker()
        self.media.set_paths([])
        self.media.changed.connect(self.show_media, Qt.ConnectionType.QueuedConnection)
        side.addWidget(QLabel("背景の素材"))
        side.addWidget(self.media)
        self.timeline = QSlider(Qt.Orientation.Horizontal)
        self.timeline.setTracking(False)
        self.timeline.valueChanged.connect(self.show_frame)
        side.addWidget(self.timeline)
        self.live = QCheckBox("実データを重ねる")
        self.live.toggled.connect(self.toggle_live)
        side.addWidget(self.live)
        self.live_status = QLabel()
        self.live_busy = QProgressBar()
        self.live_busy.setRange(0, 0)
        self.live_busy.setFixedHeight(5)
        self.live_busy.setTextVisible(False)
        side.addWidget(self.live_status)
        side.addWidget(self.live_busy)
        self.set_live_status("")
        grid_controls = QHBoxLayout()
        self.grid = QCheckBox("グリッドに吸着")
        self.spacing = QSpinBox()
        self.spacing.setRange(4, 512)
        self.spacing.setValue(16)
        self.spacing.setSuffix(" px")
        self.spacing.setAccessibleName("グリッド間隔")
        grid_controls.addWidget(self.grid)
        grid_controls.addWidget(self.spacing)
        side.addLayout(grid_controls)
        self.grid.toggled.connect(self.update_grid)
        self.spacing.valueChanged.connect(self.update_grid)
        self.update_grid()
        self.clock = QLabel()
        side.addWidget(self.clock)
        self.listing = InlinePicker("オーバーレイを選択", "部品なし")
        self.listing.changed.connect(self.select)
        side.addWidget(QLabel("オーバーレイ"))
        side.addWidget(self.listing)
        attributes = QPushButton("部品の属性を編集")
        attributes.clicked.connect(lambda: self.guard(self.edit_attributes))
        side.addWidget(attributes)
        raw_toggle = QCheckBox("詳細設定（JSON）")
        side.addWidget(raw_toggle)
        self.properties = QPlainTextEdit()
        raw_toggle.toggled.connect(self.properties.setVisible)
        self.properties.hide()
        side.addWidget(self.properties)
        for title, fn in [("部品の設定を適用", self.apply_properties), ("グラフの線色", lambda: self.graph_line("color")),
                          ("グラフの線幅", lambda: self.graph_line("width")),
                          ("画像アセットを読み込む", self.icon), ("実データでプレビュー", lambda: self.run("preview")),
                          ("選択素材を試し出力", lambda: self.run("sample")), ("全体を生成", lambda: self.run("all"))]:
            b = QPushButton(title)
            b.clicked.connect(lambda checked=False, f=fn: self.guard(f))
            side.addWidget(b)
            if fn == self.apply_properties:
                b.hide()
                raw_toggle.toggled.connect(b.setVisible)
        side.addStretch()
        split = QSplitter()
        split.addWidget(self.view)
        split.addWidget(panel)
        split.setSizes([900, 380])
        self.setCentralWidget(split)
        bar = self.addToolBar("プロジェクト")
        for title, fn in [("新規", self.new), ("開く", self.choose), ("保存", self.save), ("元に戻す",lambda: self.history(False)),
                          ("やり直す",lambda: self.history(True)), ("前面へ",lambda: self.reorder(1)),
                          ("背面へ",lambda: self.reorder(-1)),
                          ("部品を追加", self.add_layer), ("素材・出力先", self.choose_path), ("時刻補正", self.timing), ("プロジェクト設定", self.settings)]:
            bar.addAction(title, lambda checked=False, f=fn: self.guard(f))

    def guard(self, fn):
        try:
            return fn()
        except Exception as exc:
            QMessageBox.warning(self, "設定を確認してください", str(exc))

    def discard(self):
        return not self.dirty or QMessageBox.question(self, "未保存の変更", "変更を破棄しますか？") == QMessageBox.StandardButton.Yes

    def closeEvent(self, event):
        if self.job or not self.discard():
            event.ignore()
            if self.job:
                self.statusBar().showMessage("処理が終了してから閉じてください")
        else:
            self.stop_live()
            self.stop_frame()
            event.accept()

    def changed(self):
        self.dirty = True
        self.setWindowTitle(f"{self.path.name} * — FIT Video Overlay")

    def choose(self):
        name, _ = QFileDialog.getOpenFileName(self, "設定を開く", "", "JSON (*.json)")
        if name and self.discard() and not self.job:
            self.open_path(name)

    def new(self):
        if self.job or not self.discard():
            return
        name, _ = QFileDialog.getSaveFileName(self, "新規プロジェクト", "", "JSON (*.json)")
        if not name:
            return
        doc = {"input": {"mp4_dir": ".", "fit_path": "activity.fit", "output_dir": "output"},
               "processing": {"overlay_backend": "temp_files"}, "layout": {"reference_resolution":[1920,1080]},
               "encoding": {key: shutil.which(tool) or tool for key, tool in
                            [("ffmpeg_binary","ffmpeg"),("ffprobe_binary","ffprobe")]},
               "overlays":[{"id":"time","type":"time","x":20,"y":20,"width":420,"height":80}]}
        path = Path(name)
        tmp = snapshot(path, doc)
        try:
            load_processor_config(tmp)
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
        self.open_path(path)

    def open_path(self, name):
        path = Path(name).resolve()
        config = load_processor_config(path)
        self.document = json.loads(path.read_text(encoding="utf-8"))
        self.path = path
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.processor = OverlayVideoProcessor(config)
        self.dirty = False
        self.setWindowTitle(f"{path.name} — FIT Video Overlay")
        self.refresh()

    def layers(self):
        return self.document.get("overlays", [])

    def refresh(self):
        self.stop_live()
        self.scene.clear()
        config = self.processor.config
        w, h = config.layout.reference_resolution or (1920, 1080)
        self.scene.setSceneRect(0, 0, w, h)
        self.bg = self.scene.addPixmap(QPixmap())
        self.bg.setZValue(-1)
        self.items = []
        self.listing.set_items([overlay.id for overlay in config.overlays])
        for i, overlay in enumerate(config.overlays):
            item = Layer(self, i, overlay)
            self.scene.addItem(item)
            item.setVisible(overlay.enabled)
            self.items.append(item)
        self.select(0 if self.items else -1)
        old = self.media.currentData()
        paths = sorted(config.mp4_dir.iterdir()) if config.mp4_dir.is_dir() else []
        self.media.set_paths(p for p in paths if p.is_file() and p.suffix.lower() in VIDEO_SUFFIXES | IMAGE_SUFFIXES)
        self.restore_tick = self.timeline.value() if old == self.media.currentData() else 0
        self.show_media()
        self.restore_tick = 0
        self.view.fitInView(self.scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def select(self, index):
        if not 0 <= index < len(self.layers()):
            self.index = None
            self.properties.clear()
            return
        self.index = index
        self.listing.set_index(index)
        self.scene.clearSelection()
        self.items[index].setSelected(True)
        self.properties.setPlainText(json.dumps(self.layers()[index], ensure_ascii=False, indent=2))

    def stop_frame(self):
        job = self.frame_job
        self.frame_job = None
        if job:
            job.kill()
            job.waitForFinished(3000)

    def show_media(self):
        self.stop_frame()
        self.bg.setPixmap(QPixmap())
        self.clock.clear()
        path = self.media.currentData()
        self.timeline.setEnabled(False)
        if not path:
            return
        try:
            if Path(path).suffix.lower() in VIDEO_SUFFIXES:
                info = ffmpeg.probe(path, cmd=str(self.processor.config.ffprobe_binary))
                stream = next(s for s in info["streams"] if s["codec_type"] == "video")
                self.fps = self.processor._stream_frame_rate(stream)
                self.timeline.blockSignals(True)
                self.timeline.setRange(0,max(0,math.ceil(float(stream["duration"])*self.fps)-1))
                self.timeline.setValue(getattr(self, "restore_tick", 0))
                self.timeline.blockSignals(False)
                self.timeline.setEnabled(True)
            self.show_frame()
        except Exception as exc:
            self.statusBar().showMessage(str(exc))

    def show_frame(self):
        path = self.media.currentData()
        if not path:
            return
        self.request_layers()
        try:
            if self.timeline.isEnabled():
                sec = self.timeline.value()/self.fps
                stream = ffmpeg.input(path, ss=sec, **({"noautorotate":None} if self.processor.config.noautorotate else {}))
                # Drain the newest seek only. Old results must never replace a newer frame.
                self.stop_frame()
                frame_job = QProcess(self)
                self.frame_job = frame_job
                command = stream.filter("scale", 960, -2).output(
                    "pipe:", format="image2pipe", vcodec="mjpeg", vframes=1
                ).compile(cmd=str(self.processor.config.ffmpeg_binary))

                def received(code, status):
                    if self.frame_job is frame_job:
                        self.frame_job = None
                        if not code and self.media.currentData() == path:
                            pix = QPixmap()
                            pix.loadFromData(bytes(frame_job.readAllStandardOutput()))
                            self.set_background(pix)
                        elif code:
                            self.statusBar().showMessage(bytes(frame_job.readAllStandardError()).decode(errors="replace")[-400:])
                    frame_job.deleteLater()

                frame_job.finished.connect(received)
                frame_job.start(command[0], command[1:])
                self.clock.setText(f"{sec:.3f} 秒")
                return
            else:
                pix = QPixmap(path)
                timestamp = self.processor._read_exif_shot_time(Path(path))
                self.clock.setText(f"EXIF {timestamp}" if timestamp is not None else
                                   f"更新時刻 {self.processor._read_image_shot_time(Path(path))}")
            self.set_background(pix)
        except Exception as exc:
            self.statusBar().showMessage(str(exc))

    def update_grid(self):
        enabled = self.grid.isChecked()
        self.spacing.setEnabled(enabled)
        self.view.grid_step = self.spacing.value() if enabled else 0
        self.view.viewport().update()

    def set_live_status(self, message, busy=False):
        self.live_status.setText(message)
        self.live_status.setVisible(bool(message))
        self.live_busy.setVisible(busy)

    def toggle_live(self, enabled):
        if enabled:
            self.request_layers()
        else:
            self.stop_live()
            for item in getattr(self, "items", []):
                item.pixmap = item.example
                item.update()

    def stop_live(self):
        self.set_live_status("")
        job = self.live_job
        self.live_job = None
        self.live_request = self.live_pending = None
        if job:
            job.kill()
            job.waitForFinished(3000)
            self.live_dir.cleanup()
            job.deleteLater()

    def request_layers(self):
        media = self.media.currentData()
        if not media or not self.live.isChecked():
            return
        request = {"media": media, "seconds": self.timeline.value()/self.fps if self.timeline.isEnabled() else 0}
        self.live_pending = request
        if self.live_job is None:
            job = QProcess(self)
            self.live_dir = tempfile.TemporaryDirectory(prefix="overlay_preview_")
            config = snapshot(self.path, self.document)
            self.live_job = job
            self.set_live_status("実データの準備を開始中", True)
            job.setWorkingDirectory(str(ROOT))
            def receive():
                while job.canReadLine():
                    response = json.loads(bytes(job.readLine()))
                    if self.live_job is not job:
                        return
                    if "progress" in response:
                        self.set_live_status(response["progress"], True)
                        continue
                    if self.live_pending == self.live_request:
                        self.live_pending = None
                    if self.live_pending is None:
                        if "error" in response:
                            self.set_live_status("実データの表示に失敗しました")
                            self.statusBar().showMessage(response["error"])
                        else:
                            self.set_live_status("実データを表示中")
                            for item in self.items:
                                if item.name in response["files"]:
                                    image = QImage(response["files"][item.name])
                                    item.pixmap = QPixmap.fromImage(image)
                                    item.update()
                    self.live_request = None
                    self.dispatch_layers()
            def ended(*args):
                config.unlink(missing_ok=True)
                if self.live_job is job:
                    self.live_job = None
                    self.live_dir.cleanup()
                    self.live.setChecked(False)
                    self.set_live_status("実データの準備・描画に失敗しました")
                    job.deleteLater()
            job.readyReadStandardOutput.connect(receive)
            job.finished.connect(ended)
            job.started.connect(self.dispatch_layers)
            job.errorOccurred.connect(lambda error: ended() if error == QProcess.ProcessError.FailedToStart else None)
            job.readyReadStandardError.connect(lambda: self.statusBar().showMessage(
                bytes(job.readAllStandardError()).decode(errors="replace").strip().split("\n")[-1]))
            job.start(sys.executable, ["-u", "-m", "fit_overlay.editor_job", "layers", str(config), self.live_dir.name])
        else:
            if not self.live_request:
                self.set_live_status("選択フレームを描画中", True)
            self.dispatch_layers()

    def dispatch_layers(self):
        if self.live_pending and not self.live_request and self.live_job and self.live_job.state() == QProcess.ProcessState.Running:
            self.live_request = self.live_pending
            self.live_pending = None
            self.live_job.write((json.dumps(self.live_request) + "\n").encode())

    def set_background(self, pix):
        if pix.isNull():
            self.statusBar().showMessage("背景を読み込めません")
            return
        r = self.scene.sceneRect()
        ratio = min(r.width()/pix.width(), r.height()/pix.height())
        self.bg.setPixmap(pix)
        self.bg.setScale(ratio)
        self.bg.setPos((r.width()-pix.width()*ratio)/2, (r.height()-pix.height()*ratio)/2)

    def remember(self):
        self.undo_stack.append(deepcopy(self.document))
        self.redo_stack.clear()

    def history(self, redo):
        source, target = ((self.redo_stack, self.undo_stack) if redo else
                          (self.undo_stack, self.redo_stack))
        if source:
            target.append(deepcopy(self.document))
            self.update_document(source.pop(), record=False)

    def reorder(self, step):
        if self.index is None:
            return
        dest = self.index + step
        if 0 <= dest < len(self.layers()):
            doc = deepcopy(self.document)
            rows = doc["overlays"]
            rows[self.index], rows[dest] = rows[dest], rows[self.index]
            self.update_document(doc)
            self.select(dest)

    def update_document(self, doc, record=True):
        tmp = snapshot(self.path, doc)
        try:
            config = load_processor_config(tmp)
        finally:
            tmp.unlink(missing_ok=True)
        index = self.index
        if record:
            self.remember()
        self.document = doc
        self.processor = OverlayVideoProcessor(config)
        self.changed()
        self.refresh()
        if index is not None:
            self.select(index)

    def edit_attributes(self):
        if self.index is not None:
            AttributeDialog(self).exec()

    def apply_properties(self):
        if self.index is None:
            return
        doc = dict(self.document, overlays=list(self.layers()))
        doc["overlays"][self.index] = json.loads(self.properties.toPlainText())
        self.update_document(doc)

    def add_layer(self):
        if not self.path:
            return
        kind, ok = choose_item(self, "部品を追加", "種類",
            ["time", "metric", "text", "graph", "map"], 0, False)
        if not ok:
            return
        ids = {row["id"] for row in self.layers()}
        number = 1
        while f"{kind}_{number}" in ids:
            number += 1
        row = dict(type=kind, id=f"{kind}_{number}", x=20, y=20, width=400, height=100)
        if kind in ("metric", "graph", "text"):
            places = self.processor.config.place_names
            row["column"] = places.column if kind == "text" and places.enabled else "speed"
        if kind == "map":
            row.update(height=400, use_icon=False)
        doc = deepcopy(self.document)
        doc.setdefault("overlays", []).append(row)
        self.update_document(doc)
        self.select(len(self.layers()) - 1)

    def timing(self):
        if not self.path:
            return
        doc = deepcopy(self.document)
        processing = doc.setdefault("processing", {})
        dialog = QDialog(self)
        dialog.setWindowTitle("時刻補正")
        form = QFormLayout(dialog)
        offset = QDoubleSpinBox()
        offset.setRange(-31536000, 31536000)
        offset.setDecimals(3)
        offset.setValue(processing.get("fit_time_offset_seconds", 0))
        form.addRow("FIT 全体（秒）", offset)
        editors = {}
        for key, label in (("fit_time_offsets", "FIT 区間補正"),
                           ("media_time_offsets", "動画の撮影時刻補正"),
                           ("fit_timestamp_correlation", "FIT 内部時計の補正")):
            default = {"enabled": False} if key == "fit_timestamp_correlation" else []
            editor = QPlainTextEdit(json.dumps(processing.get(key, default), ensure_ascii=False, indent=2))
            form.addRow(label, editor)
            editors[key] = editor
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec():
            processing["fit_time_offset_seconds"] = offset.value()
            processing.update({key: json.loads(widget.toPlainText()) for key, widget in editors.items()})
            self.update_document(doc)

    def choose_path(self):
        if not self.path:
            return
        fields = {"素材フォルダー": "mp4_dir", "FITファイル": "fit_path", "出力フォルダー": "output_dir"}
        label, ok = choose_item(self, "素材・出力先", "変更する項目", list(fields), 0, False)
        if not ok:
            return
        key = fields[label]
        current = getattr(self.processor.config, key)
        if key == "fit_path":
            selected, _ = QFileDialog.getOpenFileName(self, label, str(current.parent), "FIT (*.fit *.FIT)")
        else:
            selected = QFileDialog.getExistingDirectory(self, label, str(current))
        if selected:
            path = Path(selected)
            if path.is_relative_to(self.path.parent):
                path = path.relative_to(self.path.parent)
            doc = deepcopy(self.document)
            doc["input"][key] = path.as_posix()
            self.update_document(doc)

    def settings(self):
        if not self.path:
            return
        keys = ("input","resources","processing","encoding")
        value,ok = QInputDialog.getMultiLineText(self, "入出力・時刻設定","秒単位の補正値・素材パス",
            json.dumps({k:self.document[k] for k in keys if k in self.document},ensure_ascii=False,indent=2))
        if ok:
            edits=json.loads(value)
            if not isinstance(edits,dict) or set(edits)-set(keys):
                raise ValueError("入出力・処理・エンコード設定を指定してください")
            self.update_document({**{k:v for k,v in self.document.items() if k not in keys}, **edits})

    def graph_line(self, field):
        if self.index is None or self.layers()[self.index]["type"] != "graph":
            return
        row = json.loads(self.properties.toPlainText())
        target = row
        effective = self.processor.config.overlays[self.index]
        if row.get("series"):
            labels = [f"{i + 1}. {entry.get('column', '')}" for i, entry in enumerate(row["series"])]
            choice, ok = choose_item(self, "系列", "変更する線", labels, 0, False)
            if not ok:
                return
            series = labels.index(choice)
            target = row["series"][series]
            effective = effective.series[series]
        if field == "color":
            initial = QColor(*(effective.line_color or (255, 255, 255)))
            color = QColorDialog.getColor(initial, self)
            if not color.isValid():
                return
            value = list(color.getRgb()[:3])
            legacy = "line_color"
        else:
            value, ok = QInputDialog.getDouble(self, "グラフの線幅", "線幅",
                                                effective.line_thickness or 1, 0.01, 1000, 2)
            if not ok:
                return
            legacy = "line_thickness"
        target.setdefault("style_overrides", {}).setdefault("line", {})[field] = value
        target.pop(legacy, None)
        self.properties.setPlainText(json.dumps(row, ensure_ascii=False, indent=2))
        self.apply_properties()

    def icon(self):
        if self.index is None:
            return
        row = json.loads(self.properties.toPlainText())
        choices = ["背景画像"]
        if row["type"] == "map":
            choices = ["現在地アイコン"]
            if row.get("directional_icons"):
                choices += list(row["directional_icons"])
        role, ok = choose_item(self, "アセットの用途", "用途", choices, 0, False)
        if not ok:
            return
        name,_=QFileDialog.getOpenFileName(self,"画像を選択","","画像 (*.png *.jpg *.jpeg)")
        if name:
            source=Path(name)
            data=source.read_bytes()
            target=self.path.parent/"assets"/(hashlib.sha256(data).hexdigest()[:12]+"_"+source.name)
            target.parent.mkdir(exist_ok=True)
            if not target.exists():
                target.write_bytes(data)
            asset_path = target.relative_to(self.path.parent).as_posix()
            if role == "現在地アイコン":
                row.update(use_icon=True, icon=asset_path, directional_icons=None)
            elif role == "背景画像":
                row["background"] = {"type": "image", "path": asset_path}
            else:
                row["directional_icons"][role] = asset_path
                row["use_icon"] = True
            self.properties.setPlainText(json.dumps(row,ensure_ascii=False,indent=2))
            self.apply_properties()

    def save(self):
        if self.path:
            tmp=snapshot(self.path,self.document)
            try:
                load_processor_config(tmp)
                os.replace(tmp,self.path)
            finally:
                tmp.unlink(missing_ok=True)
            self.dirty=False
            self.setWindowTitle(f"{self.path.name} — FIT Video Overlay")

    def run(self, mode):
        if not self.path or self.job:
            return
        media=self.media.currentData()
        if mode != "all" and not media:
            raise ValueError("素材を選んでください")
        tmp=snapshot(self.path,self.document)
        job=QProcess(self)
        self.job=job
        job.setWorkingDirectory(str(ROOT))
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        job.setProcessEnvironment(env)
        dest=self.processor.config.output_dir/"editor_trials"
        args=([str(ROOT/"fit2mp4.py"),"--config",str(tmp)] if mode=="all" else
              ["-m","fit_overlay.editor_job",str(tmp),mode,media,str(self.timeline.value()/self.fps if self.timeline.isEnabled() else 0),str(dest)])
        job.readyReadStandardError.connect(lambda: self.statusBar().showMessage(
            bytes(job.readAllStandardError()).decode(errors="replace").strip().split("\n")[-1]))
        def finished(code, status):
            tmp.unlink(missing_ok=True)
            self.job=None
            output=bytes(job.readAllStandardOutput()).decode(errors="replace").strip().splitlines()
            if code==0 and mode=="preview" and output:
                dlg=QMessageBox(self)
                dlg.setWindowTitle("実データプレビュー")
                dlg.setIconPixmap(QPixmap(output[-1]).scaled(960,540,Qt.AspectRatioMode.KeepAspectRatio))
                dlg.exec()
            if code==0:
                self.statusBar().showMessage(f"出力完了  {self.processor.config.output_dir if mode=='all' else dest}")
            else:
                QMessageBox.warning(self,"生成失敗",self.statusBar().currentMessage())
            job.deleteLater()
        def failed(error):
            if error == QProcess.ProcessError.FailedToStart:
                tmp.unlink(missing_ok=True)
                self.job = None
                QMessageBox.warning(self, "起動失敗", job.errorString())
                job.deleteLater()

        job.errorOccurred.connect(failed)
        job.finished.connect(finished)
        job.start(sys.executable, args)
