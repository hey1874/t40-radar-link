import io
import os
from pathlib import Path
import struct
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from PySide6 import QtWidgets

from host import cloud_io as cio
from host.t40_cloud_view import ReplaySource


class CloudIOTest(unittest.TestCase):
    def test_full_snapshot_and_invalid_data(self):
        raw = bytearray(905400)
        for i in range(360):
            base = i * 2515
            raw[base:base + 2] = bytes([1, 125])
            struct.pack_into("<H", raw, base + 5, i | 0x8000)
            for j in range(125):
                struct.pack_into("<f12xH", raw, base + 15 + j * 20, j + 0.5, 90)
        rows, stats = cio.inspect_sectors(raw)
        self.assertEqual(stats, dict(active=360, reported=45000, invalid=0, beyond7=42480))
        np.testing.assert_equal(rows[-1], [359, 124, 359, 124.5, 90])
        raw[0] = 0
        for j, value in enumerate([0, -1, float("nan"), float("inf")]):
            struct.pack_into("<f", raw, 2515 + 15 + j * 20, value)
        rows, stats = cio.inspect_sectors(raw)
        self.assertEqual(stats["invalid"], 4)
        self.assertEqual(len(rows), 45000 - 125 - 4)
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.bin"
            path.write_bytes(raw)
            window = cio.sector_window(path)
            window.show()
            app.processEvents()
            window.close()
        for invalid in [raw[:-1], raw + b"x", b"\x01\x7e" + raw[2:], b"\x02" + raw[1:]]:
            with self.assertRaises(ValueError):
                cio.inspect_sectors(invalid)

    def test_exchange(self):
        data = np.array([[2.3, 4, -0.1234, 5], [3, 6, 7, 11]])
        with tempfile.TemporaryDirectory() as folder:
            for ext, marker, count in [("ply", "end_header", "element vertex 2"),
                                       ("pcd", "DATA ascii", "POINTS 2")]:
                path = Path(folder) / ("cloud." + ext)
                cio.export_points(path, 123, data.T[:3], data[:, 3])
                header, body = path.read_text().split(marker)
                self.assertIn(count, header)
                self.assertIn("seq 123", header)
                np.testing.assert_allclose(np.loadtxt(io.StringIO(body)), data)

    def test_replay_and_truncation(self):
        stream = io.BytesIO()
        stream.write(cio.MAGIC)
        expected = [(100, b"abc"), (105, b"12345")]
        for stamp, packet in expected:
            cio.write_packet(stream, stamp, packet)
        raw = stream.getvalue()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "capture.t40raw"
            path.write_bytes(raw)
            actual = []
            source = ReplaySource(path, lambda t, p, _: actual.append((t, p)), 2, False)
            source.running = True
            source.run()
            self.assertEqual(expected, actual)
        for broken in [raw[:-1], raw[:-7], b"wrong", raw + cio.HEADER.pack(90, 0),
                       raw + cio.HEADER.pack(105, 65536)]:
            with self.assertRaises(ValueError):
                list(cio.read_packets(io.BytesIO(broken)))
