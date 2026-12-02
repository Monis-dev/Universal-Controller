import numpy as np
from wordfreq import zipf_frequency

ALPHA = 0.09
MIN_ZIPF = 2.5
N = 32
W_ENDS = 0.18

def resample(points, n=N):
    pts = np.asarray(points, dtype=float)
    keep = np.r_[True, np.any(np.diff(pts, axis=0) != 0, axis=1)]
    pts = pts[keep]
    if len(pts) == 1:
        return np.repeat(pts, n, axis=0)
    seg = np.hypot(*np.diff(pts, axis=0).T)
    d = np.concatenate(([0], np.cumsum(seg)))
    t = np.linspace(0, d[-1], n)
    return np.column_stack((np.interp(t, d, pts[:, 0]), np.interp(t, d, pts[:, 1])))

class PathDecoder:
    def __init__(self, layout, dictionary_path):
        self.centers = {k["char"].upper(): (k["x"] + k["width"] / 2, k["y"] + k["height"] / 2)
                        for k in layout if len(k["char"]) == 1 and k["char"].isalpha()}
        self.key_w = float(np.mean([k["width"] for k in layout]))
        self.words, self.zipf, templates = [], [], []
        with open(dictionary_path) as f:
            for line in f:
                w = line.strip().upper()
                if not w or not all(c in self.centers for c in w):
                    continue
                z = zipf_frequency(w.lower(), 'en')
                if z < MIN_ZIPF:
                    continue
                self.words.append(w)
                self.zipf.append(z)
                templates.append(resample(self._ideal(w)))
        self.zipf = np.array(self.zipf, dtype=np.float32)
        self.templates = np.array(templates, dtype=np.float32)
        self.first_xy = np.array([self.centers[w[0]] for w in self.words], dtype=np.float32)
        self.last_xy = np.array([self.centers[w[-1]] for w in self.words], dtype=np.float32)
        print(f"Decoder ready: {len(self.words)} words")

    def _nearest_key(self, pt):
        return min(self.centers, key=lambda c: (self.centers[c][0] - pt[0]) ** 2 + (self.centers[c][1] - pt[1]) ** 2)

    def _ideal(self, word):
        pts = []
        for c in word:
            p = self.centers[c]
            if not pts or p != pts[-1]:
                pts.append(p)
        return pts

    def decode(self, path, top_n=10):
        if len(path) == 0:
            return []
        p = resample(path).astype(np.float32)
        first = np.asarray(path[0], dtype=np.float32)
        last = np.asarray(path[-1], dtype=np.float32)

        d_first = np.linalg.norm(self.first_xy - first, axis=1) / self.key_w
        d_last = np.linalg.norm(self.last_xy - last, axis=1) / self.key_w

        # Pre-filter candidate words near start/end keys to avoid full-vocab diff allocations
        end_dist = d_first + d_last
        cand_idx = np.where((d_first <= 2.4) & (d_last <= 2.4))[0]
        if len(cand_idx) < 20:
            cand_idx = np.argsort(end_dist)[:min(300, len(self.words))]

        sub_templates = self.templates[cand_idx]
        diff = sub_templates - p
        cost = np.sqrt((diff * diff).sum(axis=2)).mean(axis=1) / self.key_w
        cost = cost + W_ENDS * end_dist[cand_idx]

        score = cost - ALPHA * self.zipf[cand_idx]
        top_local = np.argsort(score)[:top_n]
        return [(self.words[cand_idx[i]], float(score[i])) for i in top_local]