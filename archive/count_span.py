# -*- coding: utf-8 -*-
"""Count ILCE metadata markers in [start, end) of the card (read-only)."""
import os
import sys

SRC = r'\\.\G:'
ALIGN = 512
MARK = b'ILCE-7CM2'
BUFSZ = 8 * 1024 * 1024

start = int(sys.argv[1]) - int(sys.argv[1]) % ALIGN
end = int(sys.argv[2])
fail = b'\x00\x00\x00\x02\x09'

fd = os.open(SRC, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
os.lseek(fd, start, os.SEEK_SET)
il = 0
au = 0
pos = start
tail_i = b''
tail_a = b''
first_il = None
while pos < end:
    want = min(BUFSZ, ((end - pos) + ALIGN - 1) // ALIGN * ALIGN)
    b = os.read(fd, want)
    if not b:
        break
    b = b[:min(len(b), end - pos)]
    pos += len(b)
    s = tail_i + b
    c = s.count(MARK)
    if c and first_il is None:
        first_il = pos - len(b) - len(tail_i) + s.find(MARK)
    il += c
    tail_i = s[-(len(MARK) - 1):]
    s = tail_a + b
    au += s.count(fail)
    tail_a = s[-(len(fail) - 1):]
os.close(fd)
print('span %d..%d len=%d ILCE=%d AUD=%d first_ILCE=%s' %
      (start, end, end - start, il, au, first_il))
