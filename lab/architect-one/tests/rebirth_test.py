"""Power cut. All that survives is a few picture cards, shrunk and squashed to a JPEG. Read them, wake up, check every seed again."""
import io, subprocess, sys, json, os, tempfile
from PIL import Image
from picture import cards, rebuild

N, base = int(sys.argv[1]), int(sys.argv[2]); same = 0; A = []; B = []; K = []; tmp = tempfile.mkdtemp()
def squash(im): im = im.resize((im.width * 6 // 10, im.height * 6 // 10)); f = io.BytesIO(); im.save(f, 'JPEG', quality=40); return Image.open(io.BytesIO(f.getvalue()))
for k in range(N):
    p = os.path.join(tmp, 's%d' % k); s = str(base * 1000 + k); n = int(subprocess.check_output(['node', 'rebirth.js', 'seal', s, p])); raw = open(p, 'rb').read(); C, mark = cards(raw, k)
    if k == 0: C[0].save('his-memory-card.png')
    pics = [squash(c) for c in C][1:]                              # and lose one card entirely
    got = [g for g in rebuild(pics, mark)[0] if g['state'] == 'THE REAL ONE']; ok = bool(got) and got[0]['data'] == raw; same += ok; K.append((n, len(C)))
    if ok: open(p, 'wb').write(got[0]['data']); a, b = json.loads(subprocess.check_output(['node', 'rebirth.js', 'wake', s, p])); A.append(a); B.append(b)
m = lambda X, i: sum(x[i] for x in X) / len(X)
print('%d power cuts. Cards came back byte for byte after being shrunk to 60%%, JPEG quality 40, first card lost: %d of %d' % (N, same, N)); print('seeds on cards %.1f, cards %.1f counting the spare' % (sum(k[0] for k in K) / N, sum(k[1] for k in K) / N))
for i, t in enumerate((60, 120, 300)): print('%3d steps after waking: has %.1f right from the cards, %.1f starting from nothing' % (t, m(A, i), m(B, i)))
