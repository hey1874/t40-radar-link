"""User-space macOS transport. No network interface or loopback alias needed."""
from contextlib import ExitStack, closing
import ctypes
import platform
import sys
import time

if __package__:
    from . import mac_assets
    from .direct_can import CanSession
    from .winusb_transport import Fragments
else:
    import mac_assets
    from direct_can import CanSession
    from winusb_transport import Fragments


def usb_api():
    import usb1
    if sys.platform == "darwin":
        import libusb_package
        path = libusb_package.get_library_path()
        if not path:
            raise RuntimeError("缺少与本机架构匹配的 libusb")
        usb1.loadLibrary(ctypes.CDLL(str(path)))
    return usb1


def devices(context):
    return [d for d in context.getDeviceIterator(skip_on_error=True)
            if (d.getVendorID(), d.getProductID()) == (0x0cf3, 0x1022)]


def check():
    report = [f"{platform.system()} · {platform.machine()}"]
    try:
        mac_assets.modules()
        report.append("无线组件和固件已校验")
    except Exception as exc:
        report.append("无线组件未就绪 · " + str(exc))
    try:
        with usb_api().USBContext() as ctx:
            report.append(f"libusb 已加载 · 0CF3:1022 数量 {len(devices(ctx))}")
    except Exception as exc:
        report.append("USB 枚举失败 · " + str(exc))
    try:
        from can.interfaces.pcan.basic import PCANBasic
        PCANBasic()
        report.append("PCAN 库已加载（未打开 CAN 通道）")
    except Exception as exc:
        report.append("PCAN 可选组件未就绪 · " + str(exc))
    return "\n".join(report)


def start_radio(api, handle):
    proto = api.protocol
    proto.EndpointMap().validate(
        ep.getAddress() for config in handle.getDevice() for interface in config
        for setting in interface if (setting.getNumber(), setting.getAlternateSetting()) == (0, 0)
        for ep in setting)

    def transfer(read, request, data):
        if read:
            result = handle.controlRead(0xc0, request, 0, 0, data, timeout=3000)
            if len(result) == data:
                return bytes(result)
        elif handle.controlWrite(0x40, request, 0, 0, data, timeout=3000) == len(data):
            return
        raise IOError("USB 控制传输长度错误")

    transfer(False, proto.USB_CONTROL_REQ_SEND_BMI_CMD, proto.build_bmi_get_target_info())
    info = proto.parse_target_info(transfer(True, proto.USB_CONTROL_REQ_RECV_BMI_RESP, 12))
    if not info.is_expected_ar6004_hw30:
        raise RuntimeError("芯片不匹配，已停止初始化")
    api.boot.boot(transfer, mac_assets.directory() / "firmware")
    bulk = api.htc.HtcUsbTransport(api.usb_bulk.UsbBulk(handle))
    endpoints, mac = api.htc.connect_services(bulk, bulk(0x82, 4096))
    api.ap.start_ap(bulk, endpoints, mac)
    return bulk, endpoints, mac


class Radio:
    """Decode HTC directly into the viewer and maintain a single radar peer."""
    def __init__(self, api, bulk, endpoints, mac, emit):
        self.api, self.bulk, self.mac = api, bulk, mac
        self.endpoints, self.emit = endpoints, emit
        self.fragments = Fragments(api.network.checksum)
        self.peer = None
        self.last_seen = self.next_arp = 0.
        self.invalid = 0

    def send(self, frame):
        packet = self.api.network.pack_data(frame)
        self.bulk(2, self.api.htc.frame(self.endpoints[0x101], packet))

    def send_control(self, data):
        if self.peer is not None:
            self.send(self.api.udp_bridge.build_udp(self.mac, self.peer, 50007, data))

    def discover(self, now):
        if self.peer and now - self.last_seen > 5:
            self.disconnect()
        if self.peer or now < self.next_arp:
            return
        self.next_arp = now + 2.
        arp = (bytes.fromhex("0001080006040001") + self.mac + self.api.network.HOST_IP +
               bytes(6) + self.api.udp_bridge.RADAR_IP)
        self.send(b"\xff" * 6 + self.mac + b"\x08\x06" + arp)

    def disconnect(self):
        self.peer = None
        self.fragments.cache.clear()

    def receive(self, packet):
        try:
            ep, payload = self.api.htc.decode(packet)
            if not payload or ep not in self.endpoints.values():
                return
            if ep == self.endpoints[0x100]:
                if payload[:2] == b"\x03\x10":
                    self.disconnect()
                return
            frames = self.api.network.unpack_frames(payload)
        except ValueError:
            self.invalid += 1
            return
        for frame in frames:
            self.ethernet(frame)

    def ethernet(self, frame):
        frame = self.fragments.feed(frame)
        if frame is None or len(frame) < 14:
            return
        src = frame[6:12]
        if self.peer and src != self.peer:
            return
        arp = frame[14:]
        if frame[12:14] == b"\x08\x06":
            if (len(arp) < 28 or arp[:6] != bytes.fromhex("000108000604")
                    or arp[6:8] not in (b"\x00\x01", b"\x00\x02")
                    or arp[8:14] != src or arp[14:18] != self.api.udp_bridge.RADAR_IP
                    or arp[24:28] != self.api.network.HOST_IP):
                return
            self.peer, self.last_seen = src, time.monotonic()
        reply = self.api.network.respond(frame, self.mac)
        if reply:
            self.send(reply)
        udp = self.api.udp_bridge.parse_udp(frame)
        if udp:
            self.peer, self.last_seen = src, time.monotonic()
            if udp[1] == 40204:
                self.emit(time.monotonic_ns(), udp[2], "macusb")


class MacUSB:
    name = "macOS USB · AR6004"

    def __init__(self, emit, take, channel, active):
        self.emit, self.take, self.channel, self.active = emit, take, channel, active
        self.running = False

    def stop(self):
        self.running = False

    def run(self):
        if sys.platform != "darwin":
            raise RuntimeError("macusb 需要在 macOS 上运行")
        usb = usb_api()
        api = mac_assets.modules()
        with ExitStack() as stack:
            ctx = stack.enter_context(usb.USBContext())
            found = devices(ctx)
            if len(found) != 1:
                raise RuntimeError(f"需要一台 0CF3:1022，当前发现 {len(found)} 台")
            handle = stack.enter_context(closing(found[0].open()))
            stack.enter_context(handle.claimInterface(0))
            if self.active:
                can = CanSession(self)
                stack.callback(can.close)
            self.note("等待直连数据 · 正在初始化无线模块")
            radio = Radio(api, *start_radio(api, handle), self.emit)
            self.note("等待直连数据 · AP 已启动" + (" + PCAN" if self.active else " · 只读"))
            online = False
            stack.callback(self.session, False)
            while self.running:
                radio.discover(time.monotonic())
                if self.active:
                    if online != bool(radio.peer):
                        online = bool(radio.peer)
                        can.buf.clear()
                        self.session(online)
                    if online:
                        can.poll(radio.send_control)
                try:
                    packet = handle.bulkRead(0x82, 4096, timeout=10 if self.active else 200)
                except usb.USBErrorTimeout:
                    continue
                if packet:
                    radio.receive(bytes(packet))
