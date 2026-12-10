import argparse
from pathlib import Path
import struct
import zlib


def frame(kind, sequence, data=b''):
    body = struct.pack('<BIH', kind, sequence, len(data)) + data
    return body + struct.pack('<I', zlib.crc32(body))


def main():
    parser = argparse.ArgumentParser(description='Print RELA GATT RX frames; does not connect or move hardware.')
    parser.add_argument('file', nargs='?', type=Path)
    parser.add_argument('--mtu', type=int, default=23)
    args = parser.parse_args()
    if not 23 <= args.mtu <= 517:
        parser.error('MTU must be in 23..517')
    data = args.file.read_bytes() if args.file else b'G1 X0 Y0 F5\n'
    if not 0 < len(data) <= 256 * 1024:
        parser.error('file size must be in 1..262144 bytes')
    print('STATUS:', frame(1, 1, b'STATUS').hex(' '))
    print('BEGIN: ', frame(16, 2, struct.pack('<II', len(data), zlib.crc32(data))).hex(' '))
    block = min(128, args.mtu - 3 - 11) - 4
    sequence = 3
    for offset in range(0, len(data), block):
        print(f'DATA {offset}:', frame(17, sequence, struct.pack('<I', offset) + data[offset:offset+block]).hex(' '))
        sequence += 1
    print('END:   ', frame(18, sequence).hex(' '))
    print('START (optional):', frame(19, sequence + 1).hex(' '))
    print('CANCEL:', frame(20, sequence + 2).hex(' '))


if __name__ == '__main__':
    main()
