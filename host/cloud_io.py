"""Offline sector inspection, raw UDP capture and point cloud exchange."""
import csv
import struct
from pathlib import Path

import numpy as np


# Experimental offline layout, see README. A slot index is not a bearing.
SECTOR_BYTES = 360 * 2515
ECHO = np.dtype(dict(names=["distance", "strength"], formats=["<f4", "<u2"],
                     offsets=[0, 16], itemsize=20))
SECTOR = np.dtype(dict(names=["active", "count", "encoder", "echo"],
                       formats=["u1", "u1", "<u2", (ECHO, 125)],
                       offsets=[0, 1, 5, 15], itemsize=2515))


def inspect_sectors(raw):
    if len(raw) != SECTOR_BYTES:
        raise ValueError(f"需要 {SECTOR_BYTES} 字节扇区快照，实际 {len(raw)}")
    slots = np.frombuffer(raw, dtype=SECTOR)
    if np.any(slots["active"] > 1) or np.any(slots["count"] > 125):
        raise ValueError("活动标志或记录数越界，扇区布局不匹配")
    counts = slots["active"] * slots["count"]
    idx, record = np.nonzero(np.arange(125) < counts[:, None])
    echoes = slots["echo"][idx, record]
    dist = echoes["distance"]
    valid = np.isfinite(dist) & (dist > 0)
    rows = np.column_stack((idx, record, slots["encoder"][idx] & 1023,
                            dist, echoes["strength"]))[valid]
    return rows, dict(active=int(slots["active"].sum()), reported=len(idx),
                      invalid=int((~valid).sum()), beyond7=int((record[valid] >= 7).sum()))


def sector_window(path):
    from PySide6 import QtWidgets
    import pyqtgraph as pg

    with open(path, "rb") as f:
        rows, stats = inspect_sectors(f.read(SECTOR_BYTES + 1))
    win = QtWidgets.QWidget()
    win.setWindowTitle("T40 扇区快照 · " + Path(path).name)
    win.resize(1050, 720)
    layout = QtWidgets.QVBoxLayout(win)
    layout.addWidget(QtWidgets.QLabel(
        "活动槽 {active}/360    上报 {reported}    无效距离 {invalid}    "
        "第 8 条及以后有效回波 {beyond7}".format(**stats) + f"    有效 {len(rows)}"))
    plot = pg.PlotWidget()
    plot.setLabel("left", "斜距", units="m")
    plot.setLabel("bottom", "槽号（未经角度标定）")
    plot.showGrid(x=True, y=True)
    plot.addLegend()
    for mask, color, name in [(rows[:, 1] < 7, "#65cefb", "前 7 条"),
                              (rows[:, 1] >= 7, "#ffb54b", "其余记录")]:
        plot.plot(rows[mask, 0], rows[mask, 3], pen=None, symbol="o", symbolSize=5,
                  symbolPen=None, symbolBrush=color, name=name)
    plot.setXRange(0, 359)
    layout.addWidget(plot)
    btn = QtWidgets.QPushButton("导出有效回波 CSV")
    btn.setEnabled(bool(len(rows)))

    def save():
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(win, "导出", "sectors.csv", "CSV (*.csv)")
        if fn:
            try:
                np.savetxt(fn, rows, fmt="%d,%d,%d,%.9g,%d",
                           header="slot,record,encoder10,range_m,strength", comments="")
            except OSError as exc:
                QtWidgets.QMessageBox.warning(win, "导出失败", str(exc))

    btn.clicked.connect(save)
    layout.addWidget(btn)
    return win


def export_points(path, seq, xyz, c3):
    ext = Path(path).suffix.lower()
    size = len(c3)
    with open(path, "w", newline="", encoding="ascii") as out:
        if ext == ".ply":
            out.write("ply\nformat ascii 1.0\ncomment seq %d\nelement vertex %d\n"
                      "property float x\nproperty float y\nproperty float z\n"
                      "property float intensity\nend_header\n" % (seq, size))
        elif ext == ".pcd":
            out.write("# .PCD v0.7\n# seq %d\nVERSION 0.7\nFIELDS x y z intensity\n"
                      "SIZE 4 4 4 4\nTYPE F F F F\nCOUNT 1 1 1 1\nWIDTH %d\nHEIGHT 1\n"
                      "VIEWPOINT 0 0 0 1 0 0 0\nPOINTS %d\nDATA ascii\n" % (seq, size, size))
        else:
            writer = csv.writer(out)
            writer.writerow(("x_m", "y_m", "z_m", "c3", "seq"))
            writer.writerows((*row, seq) for row in zip(*xyz, c3))
            return
        np.savetxt(out, np.column_stack((*xyz, c3)), fmt="%.9g")


MAGIC = b"T40RAW1\n"
HEADER = struct.Struct("<QI")


def write_packet(out, stamp, payload):
    out.write(HEADER.pack(stamp, len(payload)) + payload)


def read_packets(stream):
    if stream.read(len(MAGIC)) != MAGIC:
        raise ValueError("录制文件标识错误")
    previous = 0
    while True:
        header = stream.read(HEADER.size)
        if not header:
            return
        if len(header) != HEADER.size:
            raise ValueError("录制文件帧头不完整")
        stamp, length = HEADER.unpack(header)
        if stamp < previous or length > 65535:
            raise ValueError("录制时间或包长异常")
        payload = stream.read(length)
        if len(payload) != length:
            raise ValueError("录制文件数据不完整")
        yield stamp, payload
        previous = stamp
