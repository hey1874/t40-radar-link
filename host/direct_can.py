"""Shared PCAN adapter for the macOS and Windows desktop transports."""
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


class CanSession:
    def __init__(self, owner):
        import can
        self.owner = owner
        self.buf = bytearray()
        self.seq = 0
        self.deadline = 0.0
        self.bus = can.Bus(interface="pcan", channel=owner.channel, bitrate=1000000,
                           ignore_config=True)

    def close(self):
        self.bus.shutdown()

    def poll(self, send):
        import can
        now = time.monotonic()
        if now >= self.deadline:
            self.seq += 1
            pos = wire.build_v1(0x1E21, wire.build_flight_pos(), self.seq,
                                wire.UDP_SENDER, wire.UDP_RECEIVER)
            send(pos)
            self.deadline = now + 0.02
        for _ in range(64):
            msg = self.bus.recv(0)
            if msg is None:
                break
            if msg.arbitration_id != wire.CAN_RX_ID or msg.is_extended_id or msg.is_error_frame:
                continue
            for packet in unpack_can(self.buf, msg.data):
                send(packet)
        for payload in self.owner.take():
            self.seq += 1
            try:
                frame = command(payload, self.seq)
                for off in range(0, len(frame), 8):
                    msg = can.Message(arbitration_id=wire.CAN_TX_ID, is_extended_id=False,
                                      data=frame[off:off + 8])
                    self.bus.send(msg, timeout=0.1)
            except (ValueError, can.CanError) as exc:
                self.owner.on_ack((payload[0], 3, str(exc)))
            else:
                self.owner.on_ack((payload[0], 0, "PCAN 已发送，设备状态待确认"))
