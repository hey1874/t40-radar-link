import csv
import os
import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from PySide6 import QtCore, QtWidgets
from host import t40_cloud_view as cloud

DATA = Path(__file__).resolve().parents[1] / "android/app/src/test/resources"


def packets():
    with (DATA / "frames.bin").open("rb") as f:
        while header := f.read(4):
            yield f.read(struct.unpack("<I", header)[0])


class CloudTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        args = SimpleNamespace(src="demo", rot=180, ccw=True)
        with patch.object(QtCore.QThread, "start"):
            self.win = cloud.make_window_class(args)()
        self.addCleanup(self.win.close)
        self.win.sp_thr.setValue(0)
        self.win.sp_hist.setValue(5)

    def test_android_fixture(self):
        expected = np.loadtxt(DATA / "expected.txt")
        rows = []
        for packet in packets():
            d = cloud.decode_00f0(packet)
            rows.append([d["n"], d["sum_ok"], d["seq"],
                         *(d[k][0] for k in ("az", "el", "r", "c3", "c5")),
                         cloud.rpm_from_c5(d["az"], d["c5"])])
            self.win._on_frame(d)
        np.testing.assert_allclose(rows, expected, atol=1e-6)
        self.win._tick()

    def test_bad_checksum(self):
        packet = bytearray(next(packets()))
        w = self.win
        w._on_frame(cloud.decode_00f0(packet))
        snap = w.snapshot
        state = w.hist_pts, w.n_total, w.t_last, w._cnt_frames
        for offset in (3, cloud.HDR19):
            damaged = packet.copy()
            damaged[packet.index(cloud.DUML_MAGIC) + offset] ^= 1
            w._on_frame(cloud.decode_00f0(damaged))
            self.assertIs(w.snapshot, snap)
            self.assertEqual(state, (w.hist_pts, w.n_total, w.t_last, w._cnt_frames))
        self.assertEqual(w.bad_frames, 2)
        w._watchdog()
        w._tick()

    def test_paused_views_and_export(self):
        w = self.win
        first, second = map(cloud.decode_00f0, list(packets())[:2])
        first["r"][0] = 0
        w.sp_thr.setValue(100)
        w._on_frame(first)
        w._pause(True)
        w._on_frame(second)
        keep = (first["r"] > 0) & (first["c3"] >= 100)
        x, y, z = cloud.points_xy(first["az"][keep], first["el"][keep],
                                  first["r"][keep], w._cw(), w._rot())
        for idx, coords in [(1, (y, z)), (2, (x, z)), (0, (x, y))]:
            w.view.setCurrentIndex(idx)
            np.testing.assert_allclose(w.cur_item.getData(), coords)
            self.assertEqual(w.hist_pts, 0)
            self.assertEqual(w.lbl_front.isVisible(), idx == 0)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "frame.csv"
            with patch.object(QtWidgets.QFileDialog, "getSaveFileName",
                              return_value=(str(path), "")):
                w._export()
            with path.open() as f:
                data = list(csv.reader(f))
            self.assertEqual(data[0], ["x_m", "y_m", "z_m", "c3", "seq"])
            np.testing.assert_allclose(np.array(data[1:], dtype=float).T,
                                       [x, y, z, first["c3"][keep], np.full(len(x), first["seq"])])
        w._clear()
        self.assertIsNone(w.snapshot)
        self.assertFalse(w.export_btn.isEnabled())

    def test_orbit_does_not_rotate_export(self):
        w = self.win
        w._on_frame(cloud.decode_00f0(next(packets())))
        snapshot = w.snapshot
        x, y, z = snapshot[1]
        w.view.setCurrentIndex(3)
        w.orbit(-2 * w.yaw, -2 * w.pitch)
        np.testing.assert_allclose(w.cur_item.getData(), (x, z))
        w.orbit(0, 180)
        np.testing.assert_allclose(w.cur_item.getData(), (x, y), atol=1e-10)
        self.assertIs(w.snapshot, snapshot)
        self.assertEqual(w.hist_pts, 0)

    def test_disconnect_and_final_frame(self):
        w = self.win
        self.assertFalse(w.btn_rpm.isEnabled())
        w.worker.session(True)
        self.assertTrue(w.btn_rpm.isEnabled())
        self.assertTrue(w.worker.send_cmd(2))
        w.worker.session(False)
        self.assertFalse(w.btn_rpm.isEnabled())
        self.assertFalse(w.worker.send_cmd(2))
        w.worker.session(True)
        self.assertEqual(w.worker._take_cmds(), [])
        w.offline = True
        with patch.object(cloud.time, "perf_counter", return_value=100):
            for packet in list(packets())[:2]:
                w._on_frame(cloud.decode_00f0(packet))
        w._note("数据源已停止")
        self.assertEqual(w.seq, w.snapshot[0])
        w._note("板卡日志：CAN 打开失败")
        self.assertTrue(w.link_ok)
