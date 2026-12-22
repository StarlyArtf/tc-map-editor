"""Export the supplied application logo as a multi-resolution Windows icon."""
import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage


def main():
    data = Path(__file__).resolve().parents[1] / 'src' / 'tclevel' / 'data'
    source = QImage(str(data / 'app-logo.png'))
    if source.isNull():
        raise SystemExit('Cannot read app-logo.png')
    sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
    frames = []
    for size in sizes:
        frame = source.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        if not frame.save(buffer, 'PNG'):
            raise SystemExit('Cannot encode icon frame')
        frames.append(bytes(buffer.data()))
    header = struct.pack('<HHH', 0, 1, len(frames))
    offset = len(header) + 16 * len(frames)
    entries = []
    for size, frame in zip(sizes, frames):
        entries.append(struct.pack('<BBBBHHII', size % 256, size % 256, 0, 0,
                                   1, 32, len(frame), offset))
        offset += len(frame)
    (data / 'app.ico').write_bytes(header + b''.join(entries) + b''.join(frames))


if __name__ == '__main__':
    main()
