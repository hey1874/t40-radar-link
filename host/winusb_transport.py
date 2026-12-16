"""Entry point run inside native_windows from the pinned upstream checkout."""
import os
import struct
import sys
import time


class Fragments:
    """Bounded reassembly for radar-to-host UDP with plain IPv4 headers."""
    def __init__(self, checksum):
        self.checksum = checksum
        self.cache = {}

    def feed(self, frame):
        if len(frame) < 34 or frame[12:14] != b"\x08\x00":
            return frame
        ip = frame[14:34]
        offset = int.from_bytes(ip[6:8], "big")
        if not offset & 0x3fff:
            return frame
        length = int.from_bytes(ip[2:4], "big")
        if (ip[0] != 0x45 or ip[9] != 17 or self.checksum(ip)
                or ip[12:] != bytes([192,168,8,2,192,168,8,1])
                or length <= 20 or length > len(frame) - 14):
            return None
        pos, more = (offset & 8191) * 8, offset & 8192
        chunk = frame[34:14+length]
        end = pos + len(chunk)
        if end > 65515 or (more and len(chunk) % 8):
            return None
        now = time.monotonic()
        key = (bytes(frame[6:12]), bytes(ip[4:6]))
        for old in list(self.cache):
            if now - self.cache[old][0] > 1:
                del self.cache[old]
        if len(self.cache) >= 64 and key not in self.cache:
            del self.cache[next(iter(self.cache))]
        entry = self.cache.setdefault(key, [now, {}, None, None])
        parts = entry[1]
        if pos in parts and parts[pos] == (chunk, more):
            return None
        if (len(parts) >= 128 or any(k < end and pos < k + len(v[0]) for k,v in parts.items())
                or (not more and entry[2] is not None)):
            del self.cache[key]
            return None
        parts[pos] = (chunk, more)
        if not pos:
            entry[3] = frame[:34]
        if not more:
            entry[2] = end
        if not entry[3] or entry[2] is None:
            return None
        data = bytearray()
        for start in sorted(parts):
            if len(data) != start:
                return None
            data.extend(parts[start][0])
        del self.cache[key]
        if len(data) != entry[2]:
            return None
        head = bytearray(entry[3])
        struct.pack_into("!H", head, 16, 20 + len(data))
        head[20:22] = head[24:26] = b"\0\0"
        struct.pack_into("!H", head, 24, self.checksum(bytes(head[14:])))
        return bytes(head + data)


def main():
    sys.path.insert(0, os.getcwd())
    from ath6kl_win import monitor
    from ath6kl_win.network import checksum
    import probe_winusb

    class RadarBridge(monitor.UdpBridge):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.fragments = Fragments(checksum)

        def receive(self, ethernet):
            if not self.tap_direct:
                ethernet = self.fragments.feed(ethernet)
            if ethernet is not None:
                super().receive(ethernet)

    monitor.UdpBridge = RadarBridge
    probe_winusb.main()


if __name__ == "__main__":
    main()
