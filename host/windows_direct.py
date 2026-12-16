"""Windows AR6004 transport + optional PCAN. No SocketCAN dependency."""
from contextlib import ExitStack
import select
import socket
import time

if __package__:
    from .direct_can import CanSession
else:
    from direct_can import CanSession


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
                control = listen(50007)
                can_session = CanSession(self)
                stack.callback(can_session.close)
                self.session(True)
                stack.callback(self.session, False)
            self.note("等待直连数据 " + self.name)
            while self.running:
                ready, _, _ = select.select([points, control] if self.active else [points],
                                             [], [], 0.005 if self.active else 0.1)
                for sock in ready:
                    data, addr = sock.recvfrom(65535)
                    if addr[0] == self.peer and sock is points:
                        self.emit(time.monotonic_ns(), data, self.name)
                if not self.active or not self.running:
                    continue
                can_session.poll(lambda data: control.sendto(data, (self.peer, 50007)))
