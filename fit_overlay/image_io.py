"""OpenCV image codecs with Python filesystem access for Unicode paths."""
from pathlib import Path

import cv2
import numpy as np


def read_image(path: Path, flags: int = cv2.IMREAD_COLOR) -> np.ndarray | None:
    try:
        contents = Path(path).read_bytes()
    except OSError:
        return None
    if not contents:
        return None
    return cv2.imdecode(np.frombuffer(contents, dtype=np.uint8), flags)


def write_image(path: Path, image: np.ndarray) -> bool:
    success, encoded = cv2.imencode(Path(path).suffix, image)
    if not success:
        return False
    Path(path).write_bytes(encoded.tobytes())
    return True
