import socket
import struct
import time
import unittest
from unittest.mock import Mock, patch

from bridge import t40_bridge as bridge
from host import t40_cloud_view as cloud
from host import radar_min as wire
from host.winusb_transport import Fragments
from host.windows_direct import Direct
from host.direct_can import command, unpack_can


def checksum(buf):
    n = sum(struct.unpack("!10H", buf))
    while n >> 16:
        n = (n & 65535) + (n >> 16)
    return n ^ 65535


def fragment(data, offset, more):
    ip = struct.pack("!BBHHHBBH4s4s", 69, 0, 20 + len(data), 123,
                     offset // 8 + 8192 * more, 64, 17, 0,
                     socket.inet_aton("192.168.8.2"), socket.inet_aton("192.168.8.1"))
    return bytes(12) + b"\x08\x00" + ip[:10] + struct.pack("!H", checksum(ip)) + ip[12:] + data


class LinkTests(unittest.TestCase):
    def test_out_of_order_and_missing_fragment(self):
        f = Fragments(checksum)
        data = bytes(range(256)) * 20
        parts = [fragment(data[i:i+1440], i, i + 1440 < len(data))
                 for i in range(0, len(data), 1440)]
        for i in (3, 0, 0, 2):
            self.assertIsNone(f.feed(parts[i]))
        full = f.feed(parts[1])
        self.assertEqual(full[34:], data)
        self.assertEqual(checksum(full[14:34]), 0)
        self.assertFalse(f.cache)
        f.feed(parts[0])
        f.feed(fragment(data[:64], 8, True))
        self.assertFalse(f.cache)

    def test_bridge_datagram(self):
        b = Mock()
        b.args.udp_port = 40204
        b.args.radar_ip = "192.168.8.2"
        b.stat = dict(udp_pkts=0, udp_bytes=0)
        packet = bytes(4846)
        with patch.object(socket, "socket") as factory:
            sock = factory.return_value
            sock.recvfrom.side_effect = [(packet, (b.args.radar_ip, 40204)), KeyboardInterrupt()]
            with self.assertRaises(KeyboardInterrupt):
                bridge.Bridge.udp_reader(b)
            sock.recvfrom.assert_called_with(65535)
            self.assertEqual(b.push.call_args.args[1][2:], packet)

    def test_read_only_and_range(self):
        b = Mock()
        for active, payload in [(False, b"\x02"), (True, b"\x01\x09\x07"),
                                (True, b"\x02\x00"), (True, b"\x06")]:
            b.args.local_control = active
            bridge.Bridge.handle_cmd(b, payload)
            self.assertNotEqual(b.push.call_args.args[1][1], 0)
        b.can_send_raw.assert_not_called()
        b.can_send_duml.assert_not_called()

    def test_pcan_reassembly(self):
        frame = command(b"\x02", 123)
        self.assertEqual(wire.parse_v1(frame)["seq"], 123)
        buf = bytearray()
        self.assertEqual(list(unpack_can(buf, frame[:8])), [])
        self.assertEqual(list(unpack_can(buf, frame[8:])), [frame])
        self.assertEqual(list(unpack_can(buf, frame[:-1] + bytes([frame[-1]^1]))), [])
        with self.assertRaises(ValueError):
            command(b"\x01\xff\xff", 1)

    def test_direct_loopback(self):
        received = []
        def emit(ts, data, who):
            received.append(data)
            direct.stop()
        direct = Direct("winusb", emit, None, None, False)
        direct.running = True
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            try:
                sender.bind(("127.0.0.2", 0))
            except OSError as exc:
                import errno
                if exc.errno == errno.EADDRNOTAVAIL:
                    self.skipTest("Windows loopback alias unavailable")
                raise
            direct.note = lambda _: sender.sendto(bytes(4846), ("127.0.0.1", 40204))
            import threading
            timer = threading.Timer(2, direct.stop)
            timer.start()
            try:
                direct.run()
            finally:
                timer.cancel()
        self.assertEqual(received, [bytes(4846)])

    def test_pcap_gap(self):
        seen = []
        src = cloud.PcapSource("", lambda *args: seen.append(time.monotonic()), loop=False)
        src.running = True
        src._read = lambda _: []
        src._udp_40204 = lambda _: [(0, b"a"), (0.35, b"b")]
        src.run()
        self.assertGreaterEqual(seen[1] - seen[0], 0.34)

    def test_hello_permissions(self):
        source = cloud.TcpSource("127.0.0.1", 46000, Mock())
        source.session = Mock()
        for caps, expected in [(7, False), (3, False), (11, True)]:
            source._dispatch(cloud.T_HELLO, bytes([caps]), 0, 1)
            source.session.assert_called_with(expected)

    def test_mock_pcan_lifecycle(self):
        import sys
        can = Mock()
        bus = can.Bus.return_value
        bus.recv.return_value = None
        direct = Direct("winusb", Mock(), Mock(return_value=[b"\x02"]), "PCAN_USBBUS1", True)
        direct.session = Mock()
        direct.note = Mock()
        direct.on_ack = lambda ack: direct.stop()
        direct.running = True
        with patch.dict(sys.modules, {"can": can}), patch.object(socket, "socket"), \
                patch("host.windows_direct.select.select", return_value=([], [], [])):
            direct.run()
        self.assertEqual(bus.send.call_count, 2)
        bus.shutdown.assert_called_once()
        direct.session.assert_called_with(False)
