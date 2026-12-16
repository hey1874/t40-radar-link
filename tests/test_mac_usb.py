"""Cross-platform driver checks. No hardware or CAN writes."""
from contextlib import nullcontext
import hashlib
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import Mock, patch

from host import mac_assets, mac_usb, t40_cloud_view


class AssetsTest(unittest.TestCase):
    def test_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "test").write_bytes(b"test")
            with patch.object(mac_assets, "HASHES", {"test": hashlib.sha256(b"test").hexdigest()}):
                mac_assets.verify(root)
                (root / "test").write_bytes(b"bad")
                with self.assertRaises(ValueError):
                    mac_assets.verify(root)

    def test_filter_usb_devices(self):
        def device(vid, pid):
            return Mock(getVendorID=lambda: vid, getProductID=lambda: pid)
        context = Mock()
        radar = device(0x0cf3, 0x1022)
        context.getDeviceIterator.return_value = [device(0x0cf3, 0x9999), radar]
        self.assertEqual(mac_usb.devices(context), [radar])


@unittest.skipUnless(os.environ.get("T40_NATIVE") or mac_assets.directory().is_dir(),
                     "run python host/mac_launcher.py --install first")
class MacUSBTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = mac_assets.modules()

    def test_unsupported_chip_cannot_boot(self):
        p = self.api.protocol
        setting = Mock()
        setting.getNumber.return_value = setting.getAlternateSetting.return_value = 0
        setting.__iter__ = lambda _: iter(Mock(getAddress=lambda n=n: n) for n in p.EndpointMap().required())
        handle = Mock()
        handle.getDevice.return_value = [[[setting]]]
        handle.controlWrite.return_value = 4
        handle.controlRead.return_value = struct.pack("<III", 0xffffffff, 12, 0)
        with patch.object(self.api.boot, "boot") as boot:
            with self.assertRaises((RuntimeError, ValueError)):
                mac_usb.start_radio(self.api, handle)
            boot.assert_not_called()

    def test_all_samples_in_reverse_fragment_order(self):
        data = (Path(__file__).resolve().parents[1] / "android/app/src/test/resources/frames.bin").read_bytes()
        out = []
        radio = mac_usb.Radio(self.api, Mock(), {0x100: 1, 0x101: 2}, bytes(6),
                              lambda ts, payload, name: out.append(payload))
        samples = []
        while data:
            n, = struct.unpack_from("<I", data)
            payload, data = data[4:4+n], data[4+n:]
            samples.append(payload)
            datagram = struct.pack("!HHHH", 40204, 40204, n + 8, 0) + payload
            for pos in reversed(range(0, len(datagram), 1440)):
                part = datagram[pos:pos+1440]
                flags = pos // 8 | (8192 if pos+len(part) < len(datagram) else 0)
                head = struct.pack("!BBHHHBBH4s4s", 69, 0, 20+len(part), len(samples),
                                   flags, 64, 17, 0, self.api.udp_bridge.RADAR_IP,
                                   self.api.network.HOST_IP)
                crc = self.api.network.checksum(head)
                ethernet = (bytes(6) + b"device\x08\x00" + head[:10] +
                            struct.pack("!H", crc) + head[12:] + part)
                radio.receive(self.api.htc.frame(2, self.api.network.pack_data(ethernet)))
        self.assertEqual(len(samples), 60)
        self.assertEqual(out, samples)
        frames = [t40_cloud_view.decode_00f0(p) for p in out]
        self.assertTrue(all(f["sum_ok"] for f in frames))
        self.assertEqual(sum(f["n"] for f in frames), 15418)
        self.assertEqual(radio.peer, b"device")
        radio.receive(self.api.htc.frame(1, b"\x03\x10" + bytes(4)))
        self.assertIsNone(radio.peer)

    def test_read_only_releases_usb_on_disconnect(self):
        h = Mock()
        h.claimInterface.return_value = nullcontext()
        h.bulkRead.side_effect = IOError("unplug")
        ctx = Mock(USBErrorTimeout=TimeoutError)
        ctx.USBContext.return_value = nullcontext(Mock())
        dev = Mock(open=lambda: h)
        s = mac_usb.MacUSB(Mock(), Mock(), "PCAN_USBBUS1", False)
        s.note, s.session, s.running = Mock(), Mock(), True
        with patch.object(mac_usb.sys, "platform", "darwin"), \
                patch.object(mac_usb, "usb_api", return_value=ctx), \
                patch.object(mac_usb, "devices", return_value=[dev]), \
                patch.object(mac_usb, "start_radio", return_value=(Mock(), {0x101: 2}, bytes(6))), \
                patch.object(mac_usb, "CanSession") as can:
            with self.assertRaisesRegex(IOError, "unplug"):
                s.run()
        can.assert_not_called()
        h.close.assert_called_once()
        s.session.assert_called_once_with(False)
