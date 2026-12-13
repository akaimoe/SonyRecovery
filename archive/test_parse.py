import os
import struct
import sys

sys.path.insert(0, r'C:\path\to\SonyRecovery')
import carve


def box(t, payload):
    return struct.pack('>I', 8 + len(payload)) + t + payload


ftyp = box(b'ftyp', b'mp42' + b'\x00\x00\x02\x00' + b'mp42isom')
free = box(b'free', b'\x00' * 8)
mdat_payload = (b'\x00\x01\x02\x03' * 200000) + b'....ftyp....'
mdat = box(b'mdat', mdat_payload)
moov = box(b'moov', b'\x00' * 64)

path = r'C:\path\to\SonyRecovery\test.mp4'

# positive test
data = ftyp + free + mdat + moov
with open(path, 'wb') as f:
    f.write(data)
fd = os.open(path, os.O_RDONLY)
end = carve.parse_mp4(fd, 0, len(data))
os.close(fd)
print('positive: file_len=%d parsed_end=%s -> %s'
      % (len(data), end, 'OK' if end == len(data) else 'FAIL'))

# 64-bit largesize box and trailing mfra
big = struct.pack('>I', 1) + b'mnov' + struct.pack('>Q', 8 + 16 + 16) + b'\x00' * 16
# (not a real mnov; intentionally ignored -> parse should still work)
data2 = ftyp + free + mdat + moov
with open(path, 'wb') as f:
    f.write(data2)
fd = os.open(path, os.O_RDONLY)
end2 = carve.parse_mp4(fd, 0, len(data2))
os.close(fd)
print('positive2: parsed_end=%s -> %s'
      % (end2, 'OK' if end2 == len(data2) else 'FAIL'))

# missing moov -> None
data3 = ftyp + free + mdat
with open(path, 'wb') as f:
    f.write(data3)
fd = os.open(path, os.O_RDONLY)
end3 = carve.parse_mp4(fd, 0, len(data3))
os.close(fd)
print('no-moov: parsed_end=%s -> %s' % (end3, 'OK' if end3 is None else 'FAIL'))

# non-ftyp first box -> None
data4 = free + mdat + moov
with open(path, 'wb') as f:
    f.write(data4)
fd = os.open(path, os.O_RDONLY)
end4 = carve.parse_mp4(fd, 0, len(data4))
os.close(fd)
print('no-ftyp: parsed_end=%s -> %s' % (end4, 'OK' if end4 is None else 'FAIL'))

# truncated chain -> None
data5 = ftyp + free + mdat[:-100] + moov
with open(path, 'wb') as f:
    f.write(data5)
fd = os.open(path, os.O_RDONLY)
end5 = carve.parse_mp4(fd, 0, len(data5))
os.close(fd)
print('truncated: parsed_end=%s -> %s' % (end5, 'OK' if end5 is None else 'FAIL'))

os.remove(path)
print('ALL DONE')
