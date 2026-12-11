"""Start the desktop layout editor."""
import os
import sys
from pathlib import Path


def configure_wslg_display():
    """Find the WSLg socket when the login session has a separate runtime dir."""
    display = os.environ.get("WAYLAND_DISPLAY")
    if sys.platform != "linux" or not display or Path(display).name != display:
        return
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime and (Path(runtime) / display).is_socket():
        return
    socket = Path("/mnt/wslg/runtime-dir") / display
    if socket.is_socket():
        os.environ["WAYLAND_DISPLAY"] = str(socket)


def configure_wslg_font(app):
    """Use a local Windows font when WSLg has no Japanese font installed."""
    if sys.platform != "linux" or not Path("/mnt/wslg").is_dir():
        return
    from PySide6.QtGui import QFontDatabase

    if QFontDatabase.families(QFontDatabase.WritingSystem.Japanese):
        return
    for filename in ("meiryo.ttc", "YuGothR.ttc", "msgothic.ttc"):
        path = Path("/mnt/c/Windows/Fonts") / filename
        if path.is_file():
            font_id = QFontDatabase.addApplicationFont(str(path))
            families = QFontDatabase.applicationFontFamilies(font_id)
            if families:
                font = app.font()
                font.setFamilies([families[0], *font.families()])
                app.setFont(font)
                return


if __name__ == "__main__":
    configure_wslg_display()
    from PySide6.QtWidgets import QApplication
    from fit_overlay.editor import Editor

    app = QApplication(sys.argv)
    configure_wslg_font(app)
    window = Editor()
    window.show()
    if len(sys.argv) > 1:
        window.open_path(sys.argv[1])
    sys.exit(app.exec())
