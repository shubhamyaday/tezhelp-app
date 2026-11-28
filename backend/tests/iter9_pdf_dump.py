# Helper (not a test): crude text dump of FPDF-generated PDFs (zlib streams, Tj operators)
import re
import sys
import zlib

for f in sys.argv[1:]:
    raw = open(f, "rb").read()
    print("=====", f)
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.S):
        try:
            data = zlib.decompress(m.group(1))
        except zlib.error:
            continue
        print(" | ".join(t.decode("latin-1") for t in re.findall(rb"\((.*?)(?<!\\)\)\s*Tj", data)))
