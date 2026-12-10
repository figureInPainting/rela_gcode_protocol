import asyncio
import struct
import zlib

RX = '6e400002-b5a3-f393-e0a9-e50e24dcca9e'
TX = '6e400003-b5a3-f393-e0a9-e50e24dcca9e'
FILE_LIMIT = 256 * 1024


def frame(kind, sequence, data=b''):
    body = struct.pack('<BIH', kind, sequence, len(data)) + data
    return body + struct.pack('<I', zlib.crc32(body))


class Notifications:
    def __init__(self):
        self.buffer = bytearray()

    def feed(self, fragment):
        self.buffer.extend(fragment)
        while len(self.buffer) >= 7:
            kind, sequence, length = struct.unpack_from('<BIH', self.buffer)
            if kind not in (0x20, 0x21, 0x22) or length > 767:
                raise ValueError('回执帧头无效，请重新连接')
            size = 11 + length
            if len(self.buffer) < size:
                return
            packet = bytes(self.buffer[:size])
            del self.buffer[:size]
            if zlib.crc32(packet[:-4]) != struct.unpack_from('<I', packet, size - 4)[0]:
                raise ValueError('回执 CRC 错误，请重新连接')
            yield kind, sequence, packet[7:-4].decode('ascii', errors='replace').strip()


class Session:
    def __init__(self, client, log):
        self.client = client
        self.log = log
        self.notifications = Notifications()
        self.active = asyncio.Event()
        self.sequence = 0
        self.pending = {}
        self.write_lock = asyncio.Lock()
        self.failure = None

    @property
    def payload_limit(self):
        return min(128, self.client.mtu_size - 14)

    def fail(self, reason):
        self.failure = reason
        self.active.set()
        for _, waiter in self.pending.values():
            if not waiter.done():
                waiter.set_exception(ConnectionError(reason))

    def notify(self, _characteristic, data):
        if self.failure:
            return
        try:
            for kind, sequence, text in self.notifications.feed(data):
                if kind != 0x20 or not text.startswith('OFFSET='):
                    self.log(f'← [{sequence}] {text}')
                if kind == 0x22 and text == 'OK BLE ACTIVE':
                    self.active.set()
                pending = self.pending.get(sequence)
                if pending and kind in pending[0] and not pending[1].done():
                    pending[1].set_result((kind, text))
        except ValueError as error:
            self.log(str(error))
            self.fail(str(error))

    async def prepare(self):
        await asyncio.wait_for(self.client.start_notify(TX, self.notify), 10)
        try:
            await asyncio.wait_for(self.active.wait(), 12)
        except asyncio.TimeoutError as error:
            raise RuntimeError('未收到 OK BLE ACTIVE；确认设备空闲、使用新版固件且 BLE 已启用') from error
        if self.failure:
            raise ConnectionError(self.failure)

    async def request(self, kind, payload=b'', expected=None):
        async with self.write_lock:
            if self.failure or not self.active.is_set() or not self.client.is_connected:
                raise ConnectionError(self.failure or 'BLE 未就绪')
            if len(payload) > self.payload_limit:
                raise ValueError(f'当前 MTU 只允许 {self.payload_limit} 字节载荷')
            self.sequence = self.sequence % 0xffffffff + 1
            sequence = self.sequence
            waiter = asyncio.get_running_loop().create_future()
            self.pending[sequence] = ((0x22, 0x21) if kind == 1 else (0x20, 0x21), waiter)
            try:
                await asyncio.wait_for(self.client.write_gatt_char(RX, frame(kind, sequence, payload), response=True), 8)
                reply_kind, reply = await asyncio.wait_for(waiter, 10 if kind in (0x12, 0x13) else 5)
            except asyncio.TimeoutError as error:
                raise RuntimeError(f'请求 #{sequence} 超时，设备镜像状态未知；不要直接重试启动') from error
            finally:
                self.pending.pop(sequence, None)
                if waiter.done() and not waiter.cancelled():
                    waiter.exception()
            if reply_kind == 0x21 or reply.startswith('ERR'):
                raise RuntimeError(reply)
            if expected is not None and reply != expected:
                raise RuntimeError(f'期望 {expected}，收到 {reply}')
            return reply

    async def command(self, text):
        payload = text.strip().encode('ascii')
        if not 1 <= len(payload) <= 127 or any(byte != 9 and not 32 <= byte <= 126 for byte in payload):
            raise ValueError('请输入一条 ASCII 命令，不要包含换行')
        self.log(f'→ {text.strip()}')
        return await self.request(1, payload)

    async def upload(self, data, progress, cancelled):
        if not 1 <= len(data) <= FILE_LIMIT:
            raise ValueError('文件大小须在 1 字节至 256 KiB 之间')
        block_size = self.payload_limit - 4
        if block_size < 4:
            raise ValueError('当前 MTU 太小，无法发送 BEGIN')
        if cancelled():
            return False
        await self.request(0x10, struct.pack('<II', len(data), zlib.crc32(data)), 'OK')
        progress(0, len(data))
        for offset in range(0, len(data), block_size):
            if cancelled():
                return False
            chunk = data[offset:offset + block_size]
            end = offset + len(chunk)
            await self.request(0x11, struct.pack('<I', offset) + chunk, f'OFFSET={end}')
            progress(end, len(data))
        if cancelled():
            return False
        await self.request(0x12, expected='READY')
        return not cancelled()
