"""Selection controls for the desktop editor."""
from PySide6.QtCore import Qt, QEvent, Signal
from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QListWidget,
    QSizePolicy, QToolButton, QVBoxLayout, QWidget,
)


class InlinePicker(QWidget):
    """Display choices in the parent layout so WSLg never creates a popup window."""
    changed = Signal(int)

    def __init__(self, label, empty=""):
        super().__init__()
        self.index = -1
        self.empty = empty
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.button = QToolButton()
        self.button.setCheckable(True)
        self.button.setArrowType(Qt.ArrowType.DownArrow)
        self.button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.button.setAccessibleName(label)
        layout.addWidget(self.button)
        self.choices = QListWidget()
        self.choices.setMaximumHeight(180)
        self.choices.hide()
        layout.addWidget(self.choices)
        self.choices.itemClicked.connect(self.choose)
        self.choices.itemActivated.connect(self.choose)
        self.choices.installEventFilter(self)
        self.button.toggled.connect(self.toggle)
        QApplication.instance().focusChanged.connect(self.focus_changed)

    def set_items(self, labels, index=0):
        self.button.setChecked(False)
        self.choices.clear()
        self.choices.addItems(labels)
        self.set_index(index if self.choices.count() else -1)
        self.button.setEnabled(bool(self.choices.count()))

    def set_index(self, index):
        self.index = index
        self.choices.setCurrentRow(index)
        item = self.choices.currentItem()
        self.button.setText(item.text() if item else self.empty)

    def toggle(self, opened):
        self.choices.setVisible(opened)
        if opened and self.index >= 0:
            self.choices.setCurrentRow(self.index)
            self.choices.scrollToItem(self.choices.currentItem())
            self.choices.setFocus()

    def choose(self, item):
        index = self.choices.row(item)
        self.button.setChecked(False)
        self.button.setFocus()
        if self.index != index:
            self.set_index(index)
            self.changed.emit(index)

    def focus_changed(self, old, new):
        if self.button.isChecked() and new is not self.button and new is not self.choices:
            self.button.setChecked(False)

    def eventFilter(self, obj, event):
        if obj is self.choices and event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.button.setChecked(False)
            self.button.setFocus()
            return True
        return super().eventFilter(obj, event)


class MediaPicker(InlinePicker):
    def __init__(self):
        super().__init__("背景の素材を選択", "素材なし")
        self.paths = []

    def set_paths(self, paths):
        previous = self.paths[self.index] if self.index >= 0 else None
        self.paths = list(paths)
        index = self.paths.index(previous) if previous in self.paths else 0
        self.set_items([path.name for path in self.paths], index)

    def currentData(self):
        return str(self.paths[self.index]) if self.index >= 0 else None


def choose_item(parent, title, label, items, current=0, editable=False):
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    layout = QFormLayout(dialog)
    picker = InlinePicker(label)
    picker.set_items(items, current)
    layout.addRow(label, picker)
    if editable:
        entry = QLineEdit(picker.button.text())
        layout.addRow("入力値", entry)
        # Selecting the current suggestion again must also replace custom text.
        picker.choices.itemClicked.connect(lambda item: entry.setText(item.text()))
        picker.choices.itemActivated.connect(lambda item: entry.setText(item.text()))
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addRow(buttons)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    value = entry.text() if editable else picker.button.text()
    dialog.deleteLater()
    return value, accepted
