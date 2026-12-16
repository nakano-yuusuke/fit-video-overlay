"""Regression tests for round-tripping a project through the optional GUI."""
import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication
from fit_overlay.editor import Editor
from fit_overlay.config import load_processor_config


def test_edit_save_and_undo_keep_other_settings(tmp_path):
    app = QApplication.instance() or QApplication([])
    path = tmp_path / "project.json"
    raw = {"input": {"mp4_dir": ".", "output_dir": "output", "fit_path": "ride.fit"},
           "processing": {"media_time_offsets": []},
           "editor_test_metadata": {"description": "保存時に維持"},
           "overlays": [{"id": "time", "type": "time", "x": 12, "y": 20,
                         "width": 300, "height": 80}]}
    path.write_text(json.dumps(raw), encoding="utf-8")
    editor = Editor()
    editor.open_path(path)
    edited = dict(raw["overlays"][0], x=125)
    editor.properties.setPlainText(json.dumps(edited))
    editor.apply_properties()
    assert editor.items[0].x() == 125
    editor.history(False)
    assert editor.items[0].x() == 12
    editor.history(True)
    editor.save()
    assert load_processor_config(path).overlays[0].x == 125
    assert json.loads(path.read_text(encoding="utf-8")) == dict(raw, overlays=[edited])
    editor.close()
    app.processEvents()


def test_new_project_media_paths_and_fit_offset(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog, QInputDialog, QDialog, QDoubleSpinBox

    app = QApplication.instance() or QApplication([])
    project = tmp_path / "嘉麻.json"
    media = tmp_path / "カメラ"
    media.mkdir()
    fit = tmp_path / "走行記録.fit"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(project), ""))
    editor = Editor()
    editor.new()
    monkeypatch.setattr("fit_overlay.editor.choose_item", lambda *args: ("素材フォルダー", True))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(media))
    editor.choose_path()
    monkeypatch.setattr("fit_overlay.editor.choose_item", lambda *args: ("FITファイル", True))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(fit), ""))
    editor.choose_path()

    def accept_offset(dialog):
        dialog.findChild(QDoubleSpinBox).setValue(-1.25)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, "exec", accept_offset)
    editor.timing()
    editor.save()
    config = load_processor_config(project)
    assert config.mp4_dir == media
    assert config.fit_path == fit
    assert config.fit_time_offset_seconds == -1.25
    editor.close()
    app.processEvents()


def test_attribute_dialog_edits_inherited_and_nested_settings(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog, QInputDialog
    from fit_overlay.attribute_editor import AttributeDialog, MISSING

    app = QApplication.instance() or QApplication([])
    geometry = dict(x=0, y=0, width=200, height=80)
    raw = {
        "input": {"mp4_dir": ".", "output_dir": "out", "fit_path": "activity.fit"},
        "styles": {"graph": {"default": {"line": {"width": 2.5}}}},
        "overlays": [
            dict(geometry, id="graph", type="graph", column="speed", series=[{"column": "speed"}]),
            dict(geometry, id="map", type="map", use_icon=False),
            dict(geometry, id="text", type="text", column="speed"),
        ],
    }
    path = tmp_path / "属性.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    editor = Editor()
    editor.open_path(path)

    def change_width(dialog):
        dialog.tree.setCurrentItem(dialog.nodes[("line", "width")])
        monkeypatch.setattr(QInputDialog, "getDouble", lambda *a, **kw: (4.5, True))
        dialog.edit()
        assert dialog.row["style_overrides"]["line"]["width"] == 4.5
        dialog.assign(("line", "width"), MISSING)
        assert dialog.nodes[("line", "width")].value == 2.5
        dialog.assign(("series", 0, "multiplier"), 3.6)
        dialog.apply()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(AttributeDialog, "exec", change_width)
    editor.edit_attributes()
    assert editor.processor.config.overlays[0].series[0].multiplier == 3.6
    assert "style_overrides" not in editor.layers()[0]
    editor.history(False)
    assert editor.document == raw
    editor.history(True)
    editor.select(1)
    dialog = AttributeDialog(editor)
    for direction in ("north", "east", "south", "west"):
        dialog.assign(("directional_icons", direction), direction + ".png")
    dialog.apply()
    editor.select(2)
    dialog = AttributeDialog(editor)
    dialog.assign(("text", "font_size"), 24)
    dialog.apply()
    editor.save()
    saved = load_processor_config(path)
    assert saved.overlays[0].series[0].multiplier == 3.6
    assert saved.overlays[1].directional_icons.north == tmp_path / "north.png"
    assert saved.overlays[2].text.font_size == 24
    editor.close()
    app.processEvents()


def test_media_list_closes_before_loading_and_on_reselection(tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    app = QApplication.instance() or QApplication([])
    editor = Editor()
    picker = editor.media
    picker.changed.disconnect(editor.show_media)
    paths = [tmp_path / f"DJI_{i:04}.MP4" for i in range(85)]
    picker.set_paths(paths)
    editor.show()
    app.processEvents()
    original_position = editor.listing.pos()
    seen = []
    picker.changed.connect(lambda: seen.append((picker.currentData(), picker.choices.isVisible())))
    for _ in range(2):
        picker.button.click()
        app.processEvents()
        assert picker.choices.isVisible() and picker.choices.height() > 0
        assert editor.listing.pos() == original_position
        item = picker.choices.item(26)
        picker.choices.scrollToItem(item)
        QTest.mouseClick(picker.choices.viewport(), Qt.MouseButton.LeftButton,
                         pos=picker.choices.visualItemRect(item).center())
        assert picker.choices.isHidden()
    assert seen == [(str(paths[26]), False)]
    picker.button.click()
    QTest.keyClick(picker.choices, Qt.Key.Key_Down)
    QTest.keyClick(picker.choices, Qt.Key.Key_Escape)
    assert picker.currentData() == str(paths[26])
    assert picker.choices.isHidden()
    editor.close()
