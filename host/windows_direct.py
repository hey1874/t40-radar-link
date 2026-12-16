"""Windows AR6004 transport + optional PCAN. No SocketCAN dependency."""
from contextlib import ExitStack
import select
import socket
import time

if __package__:
    from . import radar_min as wire
else:
    import radar_min as wire


def unpack_can(buf, chunk):
    buf.extend(chunk)
    while buf:
        if buf[0] != 0x55:
            del buf[0]
            continue
        if len(buf) < 4:
            return
        size = buf[1] | ((buf[2] & 3) << 8)
        if size < 13 or wire.crc8(buf[:3]) != buf[3]:
            del buf[0]
            continue
        if len(buf) < size:
            return
        data = bytes(buf[:size])
        del buf[:size]
        if wire.crc16(data[:-2]) == int.from_bytes(data[-2:], "little"):
            yield data


def command(payload, seq):
    op, body = payload[0], payload[1:]
    mid = {1: 0x1E80, 2: 0x1E82, 3: 0x1E09, 4: 0x1E0A}.get(op)
    if not mid or len(body) != (2 if op == 1 else 0) or int.from_bytes(body, "little") > 1800:
        raise ValueError("不支持的指令或参数")
    return wire.build_v1(mid, body, seq, wire.DUML_SENDER_ESC, wire.DUML_RECEIVER_ESC)


class Direct:
    def __init__(self, mode, emit, take, channel, active):
        self.local, self.peer = {"winusb": ("127.0.0.1", "127.0.0.2"),
                                 "tap": ("192.168.8.1", "192.168.8.2")}[mode]
        self.emit, self.take = emit, take
        self.channel, self.active = channel, active
        self.name = mode + (" + " + channel if active else " 只读")
        self.running = False

    def stop(self):
        self.running = False

    def run(self):
        with ExitStack() as stack:
            def listen(port):
                s = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
                s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1048576)
                s.bind((self.local, port))
                s.setblocking(False)
                return s

            points = listen(40204)
            if self.active:
                import can
                control = listen(50007)
                bus = can.Bus(interface="pcan", channel=self.channel, bitrate=1000000,
                              ignore_config=True)
                stack.callback(bus.shutdown)
                self.session(True)
                stack.callback(self.session, False)
            self.note("等待直连数据 " + self.name)
            buf, seq, deadline = bytearray(), 0, 0.
            while self.running:
                ready, _, _ = select.select([points, control] if self.active else [points],
                                             [], [], 0.005 if self.active else 0.1)
                for sock in ready:
                    data, addr = sock.recvfrom(65535)
                    if addr[0] == self.peer and sock is points:
                        self.emit(time.monotonic_ns(), data, self.name)
                if not self.active or not self.running:
                    continue
                now = time.monotonic()
                if now >= deadline:
                    seq += 1
                    pos = wire.build_v1(0x1E21, wire.build_flight_pos(), seq,
                                        wire.UDP_SENDER, wire.UDP_RECEIVER)
                    control.sendto(pos, (self.peer, 50007))
                    deadline = now + 0.02
                for _ in range(64):
                    msg = bus.recv(0)
                    if msg is None:
                        break
                    if msg.arbitration_id != wire.CAN_RX_ID or msg.is_extended_id or msg.is_error_frame:
                        continue
                    for packet in unpack_can(buf, msg.data):
                        control.sendto(packet, (self.peer, 50007))
                for payload in self.take():
                    seq += 1
                    try:
                        frame = command(payload, seq)
                        for off in range(0, len(frame), 8):
                            bus.send(can.Message(arbitration_id=wire.CAN_TX_ID,
                                                 is_extended_id=False, data=frame[off:off+8]),
                                     timeout=0.1)
                    except (ValueError, can.CanError) as exc:
                        self.on_ack((payload[0], 3, str(exc)))
                    else:
                        self.on_ack((payload[0], 0, "PCAN 已发送，设备状态待确认"))
