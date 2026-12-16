"""macOS app entry point. Nothing touches the radar on app launch."""
import sys
from pathlib import Path

import mac_assets
import mac_usb
import t40_cloud_view as viewer


def menu(app):
    from PySide6 import QtCore, QtWidgets as qt
    dlg = qt.QDialog()
    dlg.setWindowTitle("T40 Cloud · Mac")
    dlg.setMinimumWidth(470)
    form = qt.QVBoxLayout(dlg)
    form.setContentsMargins(24, 22, 24, 22)
    form.setSpacing(12)
    form.addWidget(qt.QLabel("<h2>T40 &nbsp;·&nbsp; RD2484R</h2>"))
    text = qt.QLabel("可直接体验三维演示。USB 直连前请准备无线组件，并核对硬件。")
    text.setWordWrap(True)
    text.setTextFormat(QtCore.Qt.PlainText)
    text.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
    form.addWidget(text)
    row = qt.QHBoxLayout()
    form.addLayout(row)
    setup, check = qt.QPushButton("准备无线组件"), qt.QPushButton("检查驱动与设备")
    setup.setAutoDefault(False)
    check.setAutoDefault(False)
    row.addWidget(setup)
    row.addWidget(check)

    class Download(QtCore.QThread):
        result = QtCore.Signal(str)

        def run(self):
            try:
                self.result.emit("组件已校验并保存到 " + str(mac_assets.install()))
            except Exception as exc:
                self.result.emit("准备失败 · " + str(exc))

    job = Download(dlg)
    job.result.connect(text.setText)
    def prepare():
        reply = qt.QMessageBox.question(
            dlg, "下载第三方组件",
            "从 GitHub 的 6liunian/t40-radar-windows 下载固定版本的无线模块和固件，"
            "核对 SHA-256 后保存到当前用户目录。请先阅读随附文档的第三方说明。\n继续下载？",
            qt.QMessageBox.Yes | qt.QMessageBox.No, qt.QMessageBox.No)
        if reply == qt.QMessageBox.Yes:
            text.setText("正在下载并验证无线组件…")
            dlg.setEnabled(False)
            job.start()

    job.finished.connect(lambda: dlg.setEnabled(True))
    setup.clicked.connect(prepare)
    check.clicked.connect(lambda: text.setText(mac_usb.check()))
    source = qt.QComboBox()
    for name, value in (("三维演示 · 合成数据", "demo"), ("打开录制、PCAP 或扇区文件", "open"),
                        ("雷达 USB 直连 · 只读", "macusb"), ("雷达 USB + PCAN-USB · 主动会话", "active"),
                        ("板卡 TCP · 192.168.9.1", "tcp://192.168.9.1:46000")):
        source.addItem(name, value)
    form.addWidget(source)
    record = qt.QCheckBox("同时录制原始包")
    record.setEnabled(False)
    source.currentIndexChanged.connect(lambda: record.setEnabled(source.currentData() not in ("open","demo")))
    form.addWidget(record)
    button = qt.QPushButton("打开点云窗口")
    button.setDefault(True)
    form.addWidget(button)
    args = []

    def go():
        mode = source.currentData()
        if mode in ("macusb", "active"):
            try:
                mac_assets.verify(mac_assets.directory())
            except Exception as exc:
                text.setText(str(exc))
                return
            if mode == "active" and qt.QMessageBox.question(
                    dlg, "PCAN 主动会话", "将启用 PCAN 和周期通信。请确认台架已固定，供电和接线已核实。",
                    qt.QMessageBox.Yes | qt.QMessageBox.No, qt.QMessageBox.No) != qt.QMessageBox.Yes:
                return
        args[:] = ["--open"] if mode == "open" else ["--src", mode]
        if mode == "active":
            args[:] = ["--src", "macusb", "--active"]
        if record.isEnabled() and record.isChecked():
            file, _ = qt.QFileDialog.getSaveFileName(dlg, "选择新文件", "capture.t40raw", "*.t40raw")
            if not file:
                return
            if Path(file).exists():
                text.setText("录制不会覆盖已存在的文件，请使用新文件名。")
                return
            args.extend(("--record", file))
        dlg.accept()

    button.clicked.connect(go)
    accepted = dlg.exec()
    job.wait()
    if not accepted:
        return 0
    return viewer.main(args)


def main():
    if sys.argv[1:2] == ["--install"]:
        print(mac_assets.install(*sys.argv[2:]))
        return 0
    if sys.argv[1:] == ["--check"]:
        print(mac_usb.check())
        return 0
    if sys.argv[1:] == ["--smoke"]:
        from PySide6 import QtCore, QtWidgets
        from can.interfaces.pcan.basic import PCANBasic
        with mac_usb.usb_api().USBContext() as ctx:
            mac_usb.devices(ctx)
        mac_assets.modules()
        app = QtWidgets.QApplication([])
        def open_demo():
            dlg = app.activeModalWidget()
            for button in dlg.findChildren(QtWidgets.QPushButton):
                if button.isDefault():
                    button.click()
                    return
            dlg.reject()

        passed = []
        def verify_demo():
            for w in app.topLevelWidgets():
                if w.isVisible() and getattr(w, "n_frame", 0) > 0 and not w.btn_rpm.isEnabled():
                    passed.append(True)
            app.closeAllWindows()

        QtCore.QTimer.singleShot(200, open_demo)
        QtCore.QTimer.singleShot(3500, verify_demo)
        code = menu(app)
        return code if passed else 1
    if len(sys.argv) > 1:
        return viewer.main()
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication([])
    return menu(app)


if __name__ == "__main__":
    sys.exit(main())
