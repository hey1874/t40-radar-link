"""Add offline launchers to a PyInstaller onedir distribution."""
import argparse
from pathlib import Path
import struct

import cloud_io


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    root = Path(__file__).resolve().parents[1]
    if not (folder / "T40Cloud.exe").is_file():
        parser.error("Point folder to the directory containing T40Cloud.exe")
    fixture = root / "android/app/src/test/resources/frames.bin"
    with fixture.open("rb") as src, (folder / "sample.t40raw").open("wb") as out:
        out.write(cloud_io.MAGIC)
        stamp = 0
        while header := src.read(4):
            length, = struct.unpack("<I", header)
            packet = src.read(length)
            if len(packet) != length:
                raise ValueError("truncated fixture")
            cloud_io.write_packet(out, stamp, packet)
            stamp += 50_000_000
    for name, options in [
        ("01-Sample-3D", "--src raw:sample.t40raw"),
        ("02-Open-File", "--open"),
        ("03-Live", "--no-wifi"),
        ("04-Record", "--no-wifi --record capture-%RANDOM%-%RANDOM%.t40raw"),
    ]:
        (folder / (name + ".cmd")).write_text(
            '@echo off\ncd /d "%~dp0"\nstart "" "T40Cloud.exe" ' + options + '\n',
            encoding="ascii")
    (folder / "使用说明.txt").write_text(
        "T40 点云上位机 · Windows x64\n"
        "请完整解压到可写目录，保留 _internal 文件夹。\n"
        "01  离线三维演示。60 帧来自项目 Android 测试样本，回放间隔设为 50 ms。\n"
        "02  打开 .t40raw、.pcap 或 905400 字节扇区 .bin 文件。\n"
        "03  连接默认板卡。04  连接并录制到本目录。请先自行连好网络。\n"
        "直接启动 exe 使用原项目默认行为，会尝试连接 t40_link WiFi。\n"
        "三维视图按住左键拖动旋转，量程控制缩放，暂停锁定画面但采集和播放继续。\n"
        "切换视图或旋转会清空历史。导出仅含当前帧，Z 相对雷达，未做地面校正。\n"
        "扇区窗口显示槽号和斜距，不提供标定方位或高度。不要把空白区当作安全区。\n",
        encoding="utf-8-sig")


if __name__ == "__main__":
    main()
