# Windows x64 直连

有两条独立通路。雷达的 AR1021x USB 接口配合 WinUSB 和用户态无线传输程序接收点云。PCAN-USB 配合 PEAK 驱动和 PCAN-Basic 处理 CAN。仅接 CAN 无法获得点云。无需 FZ3B。Mac 用户见 [macOS 用户态驱动](MACOS.md)。

## 准备

1. 先看[接线与断电检查](WIRING.md)。确认实物型号、电源、接线、安装固定和独立断电措施后才进行通电测试。
2. 在项目同级准备 [Windows 传输源码](https://github.com/6liunian/t40-radar-windows/tree/4b8ba269a904e49de473fc11b036d3e2d37a7719)。使用已有目录时可传 `-DriverRoot`。保留原许可及固件，主仓库不重新分发第三方无线代码、证书或二进制。
3. 在 Windows 设备管理器核对无线设备 USB ID 0CF3:1022、WinUSB 绑定及设备状态。只绑定目标设备。安装可信的 [PEAK 驱动及 PCAN-Basic](https://www.peak-system.com/Drivers.523.0.html)，主动模式需系统 x64 PCANBasic.dll。上游整套安装脚本还涉及根证书、TAP、路由和防火墙，先审查[部署说明](https://github.com/6liunian/t40-radar-windows/blob/4b8ba269a904e49de473fc11b036d3e2d37a7719/docs/DEPLOY.md)。本项目不会代装证书或改变系统驱动。
4. 在本仓库根目录用 PowerShell 和 64 位 Python 3.12 或 3.13 运行。已有同级源码目录时跳过前两行。

```powershell
git clone https://github.com/6liunian/t40-radar-windows.git ../t40-radar-windows
git -C ../t40-radar-windows checkout 4b8ba269a904e49de473fc11b036d3e2d37a7719
python -m pip install -r host/requirements-win.txt
.\host\start_windows.ps1 -Check
```

检查模式仅列出设备、检查依赖、加载传输入口帮助并核对固件哈希。设备列表为空时不能判为硬件通过。关闭其他占用无线设备和 UDP 端口的程序。

## 运行

```powershell
.\host\start_windows.ps1
```

默认启动无线 AP、等待进程报告 ready、打开只接收的窗口。只读表示不发电机命令，仍会初始化 USB 无线设备。窗口关闭后通知本次启动的服务退出。日志在 %TEMP% 下的 t40-usb.log 和 t40-usb.err。回环端 127.0.0.1 对接 127.0.0.2，UDP 40204 为点云，50007 为会话。自带适配器补齐 IPv4 分片重组，仅接受已知两端、无选项的 IPv4 UDP 分片。缓存上限 64 组，每组 128 片，超时 1 秒。

- `-ExistingTransport` 复用已有服务，不启动或停止外部进程。原版回环服务可能丢弃分片，建议使用本项目入口。
- `-TapGuid '{实际网卡 GUID}'` 使用已配置的 TAP，主机 192.168.8.1，雷达 192.168.8.2。先排除网段冲突，由系统重组 IP 分片。无需 TAP 时首选回环。
- `-Active -Channel PCAN_USBBUS1` 明确启用 1 Mbit/s PCAN、位置周期报文和 CAN 遥测转发，只用于固定台架。不会在连接时自动设速或使能。只通过界面接受受限控制，不转发网络发来的电机操作。位置为实验用固定值，不可用于飞行。关闭软件不等于硬件断电。
- 若传输已单独运行，可直接执行 `python host/t40_cloud_view.py --src winusb --record capture.t40raw`。打包版 T40Cloud.exe 可替代这条命令中的 Python 主程序，仍需独立无线服务。TAP 模式使用 `--src tap`。

## 验收

先做离线回放和通断检查。再核对枚举、设备状态、AP 启动、关联、40204 收包、校验通过数、序号和导出点数。若只读无点云，分别确认雷达是否主动输出、传输模式、端口独占和分片重组。先保存原包再分析，不以有窗口或有 CAN 流量认定成功。PCAN 发送成功仅说明交给驱动。实机 USB、无线关联、PCAN 收发和电源尚待现场验证。
