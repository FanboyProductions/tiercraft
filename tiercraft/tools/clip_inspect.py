"""Read-only inspector for Clip Studio .clip files: lists layers and dumps
comic-frame vector shapes, with Bezier control points. Usage: python3 -I clip_inspect.py FILE.clip"""
import sqlite3, struct, sys, tempfile, os

def main(path):
    d = open(path, 'rb').read()
    assert d[:8] == b'CSFCHUNK', 'not a .clip file'
    i = d.find(b'CHNKSQLi')
    n = struct.unpack('>Q', d[i+8:i+16])[0]
    tmp = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
    tmp.write(d[i+16:i+16+n]); tmp.close()
    c = sqlite3.connect(tmp.name)
    w, h, dpi = c.execute('select CanvasWidth, CanvasHeight, CanvasResolution from Canvas').fetchone()
    print(f'canvas {w} x {h} (unit as stored), {dpi} dpi')
    off = dict(c.execute('select ExternalID, Offset from ExternalChunk'))
    names = dict(c.execute('select MainId, LayerName from Layer'))
    for lid, vid in c.execute('select LayerId, VectorData from VectorObjectList'):
        o = off[vid.decode()]
        L = struct.unpack('>Q', d[o+8:o+16])[0]
        b = d[o+16:o+16+L]
        p = 8 + struct.unpack('>Q', b[:8])[0]
        size = struct.unpack('>Q', b[p:p+8])[0]; p += 8
        data = b[p:p+size]
        q, shape = 0, 0
        while q + 24 <= len(data):
            hs, _, ps, _, cnt, flags = struct.unpack('>6I', data[q:q+24])
            width = struct.unpack('>d', data[q+hs-12:q+hs-4])[0]
            recs = [data[q+hs+k*ps:q+hs+(k+1)*ps] for k in range(cnt)]
            kind = {0x1118: 'straight', 0x1188: 'smooth spline', 0x3188: 'freehand spline',
                    0x1128: 'quadratic Bezier', 0x1148: 'cubic Bezier'}.get(flags, 'unknown')
            shape += 1
            print(f'{names[lid]} shape {shape}: {cnt} points, {kind} (flags 0x{flags:x}), line width {width:.2f} px'
                  + ('  (borderless)' if width == 0 else ''))
            for r in recs:
                x, y = struct.unpack('>2d', r[:16])
                line = f'   ({x:.1f}, {y:.1f})'
                if ps > 88:  # Bezier: control points of the segment to the next point
                    ctl = struct.unpack(f'>{(ps-88)//8}d', r[88:ps])
                    line += '  controls ' + ' '.join(f'({ctl[j]:.1f}, {ctl[j+1]:.1f})' for j in range(0, len(ctl), 2))
                print(line)
            q += hs + cnt * ps
    c.close(); os.unlink(tmp.name)

if __name__ == '__main__':
    main(sys.argv[1])
