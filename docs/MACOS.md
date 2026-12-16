# T40 Cloud for Mac

适用 RD2484R。Mac 项目采用用户态 libusb，直接接收无线模块的 USB 数据。可选的 PEAK PCAN-USB 只处理 CAN。无线模块和 CAN 适配器是两台独立的 USB 设备。**未买 PCAN 时可以先用演示、驱动检查和 USB 只读模式。** 雷达未主动输出时，只读窗口可能一直等待。不能据此认定雷达损坏。

## 快速使用

1. 先看[24 针母座和供电核对表](WIRING.md)。电气验收前只运行演示或打开文件。方向、排针和供电不能靠接入 Mac 试错。
2. 从 [macOS 工作流](https://github.com/hey1874/t40-radar-link/actions/workflows/macos.yml) 的成功构建下载 T40Cloud-universal2。该版本包含 Apple 芯片 arm64 和 Intel x86_64 两种架构。解开外层制品和里面的 ZIP，保留完整的 T40Cloud.app。程序使用本地临时签名，未经 Apple 公证，如果系统阻止运行，可以按下文使用源码。
3. 直接启动进入选择窗口，默认三维演示。可先打开录制或 PCAP 文件。无需连接设备、启动 AP 或安装 PCAN 软件。
4. 点「准备无线组件」并确认，会从[固定源码版本](https://github.com/6liunian/t40-radar-windows/tree/4b8ba269a904e49de473fc11b036d3e2d37a7719/native_windows)下载无线代码与两份固件。请先阅读[上游许可说明](https://github.com/6liunian/t40-radar-windows/blob/4b8ba269a904e49de473fc11b036d3e2d37a7719/THIRD_PARTY_NOTICES.md)。程序只提取清单中的 11 个文件，逐个验证 SHA-256，保存在当前用户的 `~/Library/Application Support/T40Cloud/版本号/`。不会安装 Windows 驱动、根证书、内核扩展或 TAP。没有网络时可使用下方命令导入同一提交的源码 ZIP。
5. 点「检查驱动与设备」会验证本地组件，枚举 USB 并检查 CAN 库。该检查不启动无线 AP、不占用 CAN 通道。匹配的 USB ID 为 `0cf3:1022`。数量为 0 时检查数据线、Mac 配件访问授权和供电；数量大于 1 时只保留一台。库能加载不代表设备已接通。
6. 选「雷达 USB 直连 · 只读」会在接口 0 核对端点与 AR6004 hw3.0，向无线模块 RAM 初始化固件，并通过雷达自带无线模块启动开放的 radar_wifi AP（5240 MHz）。确认该频段和使用场地允许，保持环境隔离。无需切换 Mac 自己的 Wi-Fi。只读指不发电机命令，仍会执行无线初始化和必要的网络应答。关闭窗口释放 USB。如重新初始化遇到芯片状态错误，先退出所有占用设备的工具，并按设备说明重新初始化。
7. 选择录制时指定一个新文件名。保存的是 40204 载荷，导出支持 CSV、PCD、PLY。日志位于 `~/Library/Logs/T40Cloud.log`。

## 可选 PCAN-USB

适配目标为 PEAK PCAN-USB，经典 CAN 1 Mbit/s。[MacCAN 兼容清单](https://github.com/mac-can/PCBUSB-Library#supported-devices)列出 IPEH-002021 和 IPEH-002022。本项目尚未做实机选型验证。建议先验证无线模块枚举。CAN 端的实际线序和终端仍需实测。未验证其他品牌的兼容性。

- [MacCAN PCBUSB 0.13.1](https://github.com/mac-can/PCBUSB-Library/releases/tag/v0.13.1) 的 Universal 库支持 Apple 芯片和 Intel，目标系统为 macOS 15 或更高。先查[库说明](https://github.com/mac-can/PCBUSB-Library/tree/c9a2a1c40929f9a07b3e0a691de502863cab6559/Binaries/Universal_64)及[授权条款](https://github.com/mac-can/PCBUSB-Library/blob/c9a2a1c40929f9a07b3e0a691de502863cab6559/LICENSE)。应用不附带或自动安装该库。
- 在 Mac 上下载 [0.13.1 官方压缩包](https://github.com/mac-can/PCBUSB-Library/releases/download/v0.13.1/macOS_Library_for_PCANUSB_v0.13.1.tar.gz)，使用终端命令 `shasum -a 256 ~/Downloads/macOS_Library_for_PCANUSB_v0.13.1.tar.gz` 核对摘要，应为 `96bf5c4e5546e664cbd3ff0d99aa4704f23b2267d6393017ca130920519d6af4`。同意许可后，按[安装说明](https://github.com/mac-can/PCBUSB-Library/blob/c9a2a1c40929f9a07b3e0a691de502863cab6559/Binaries/Universal_64/install.txt)解压并运行其中的安装脚本。官方脚本需要管理员权限，会更新 `/usr/local/lib/libPCBUSB.dylib`，已有旧版时先确认影响。日常运行上位机不需要管理员权限。
- 重新启动程序，检查 PCAN 库。默认通道 `PCAN_USBBUS1`。确认台架固定、独立断电措施和电气连接后，才使用「雷达 USB + PCAN-USB · 主动会话」。只在发现雷达对端后发送位置周期报文并转发 CAN 遥测。不会自动设置转速或使能。PCAN 发送结果只表示交给驱动。关闭窗口不等于硬件断电。
- 若无线模块能枚举但无点，分别检查芯片识别、AP 状态、对端关联、40204 回波及校验。请勿将“能启动 App”当作通电或控制验收。此版本仅适合固定台架测试。

## 源码运行与检查

先安装与 CPU 架构匹配的 [Python 3.12](https://www.python.org/downloads/macos/)。双击根目录的 [Start-Mac.command](../Start-Mac.command)，或在该目录运行 `bash Start-Mac.command`。首次启动会在本地创建 `.venv` 并联网安装 Python 依赖。启动器不会下载雷达固件或开启无线模块。也可以按以下步骤手动运行。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r host/requirements-mac.txt
python host/mac_launcher.py
```

命令行可选入口如下。若使用 App，命令中的 `python host/mac_launcher.py` 可换成应用内的 `T40Cloud.app/Contents/MacOS/T40Cloud`。

```bash
python host/mac_launcher.py --install
# 或导入上游指定提交的本地 ZIP
python host/mac_launcher.py --install /path/to/source.zip
python host/mac_launcher.py --check
python host/mac_launcher.py --src demo
python host/mac_launcher.py --src macusb --record sample.t40raw
# PCAN 选配，显式主动模式
python host/mac_launcher.py --src macusb --active --pcan PCAN_USBBUS1
```

如果已经有完全匹配的上游目录，设置 `T40_NATIVE` 为其中的 native_windows 绝对路径，保留源文件的原始换行。路径名来自上游。Mac 不运行上游 WinUSB 启动脚本。

## 验证与限制

```bash
python -m unittest discover -s tests -v
python -m pip install 'pyinstaller>=6.16,<7'
bash macos/build.sh
dist/T40Cloud.app/Contents/MacOS/T40Cloud --smoke
```

上述本地打包命令生成当前架构的应用。GitHub 构建用一次性虚拟环境执行 `python macos/universal.py --prepare`，再运行 `bash macos/build.sh --universal2`。准备步骤会合并并替换该虚拟环境中 NumPy、libusb 和 wrapt 的二进制文件，请勿在日常开发环境中执行。打包后检查每个 Mach-O 的两个架构和应用本地签名。在 Intel 上启动成功只代表该架构运行正常。手动触发工作流时还会在 Apple 芯片上启动同一份压缩包中的应用。

[MacCAN 独立检查](https://github.com/hey1874/t40-radar-link/actions/runs/49768068023)在临时目录中验证 0.13.1 原始压缩包、库架构及 python-can 读取 API 版本。Intel Mac 返回 4.10.1.1。此检查不会打开 PCAN 通道。

完整模拟测试需先准备无线组件。测试把 60 帧样本按倒序分片封装为 HTC 数据，再验证逐字节还原、15418 点解码、错误芯片拒绝、断开清理及 CAN 模拟。Windows 专用回环地址不可用时跳过相应测试。打包后自检会从启动菜单打开演示，确认已绘制点云，且电机控制保持禁用。真实设备上的 USB 传输稳定性、AP 关联和 PCAN 双向通信待验收。Mac 直连不读取独立实时扇区，已有快照可离线打开。
