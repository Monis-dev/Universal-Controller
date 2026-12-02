import math
import time

LOCK_CFG = {
    "enabled": True,              # False: gate off, the caller keeps its own hand choice
    "acquire_mode": "palm",       # "palm": hold an open palm; "auto": lock the largest hand
    "acquire_hold_sec": 1.0,
    "auto_hold_sec": 0.5,
    "acquire_zone": (0.15, 0.10, 0.85, 0.90),   # x_min, y_min, x_max, y_max (0..1)
    "min_hand_size": 0.08,        # hands smaller than this (far away) are ignored
    "size_tolerance": 0.40,       # operator size +- this fraction
    "jump_base": 0.18,            # allowed movement per update, in frame fractions
    "jump_growth_per_sec": 0.12,  # search radius growth while a hand is lost
    "jump_max": 0.35,
    "search_timeout_sec": 3.0,    # nothing accepted this long -> release the lock
    "post_lock_max_sec": 2.0,     # wait at most this long for the locking palm to be released
}

_s = {}


def reset():
    _s.update(
        state="UNLOCKED", size=0.0, slots={}, center=(0.5, 0.5),
        last_seen=0.0, lock_time=0.0, await_release=False,
        acq_start=None, acq_center=None, acq_size=0.0, acq_progress=0.0,
    )


reset()


def configure(overrides):
    """Change settings, for example from config.json. Unknown keys are ignored."""
    for k, v in (overrides or {}).items():
        if k in LOCK_CFG:
            LOCK_CFG[k] = v


def release():
    """Unlock on purpose."""
    reset()


def _d(a, b):
    return math.hypot(a.x - b.x, a.y - b.y)


def _features(hand):
    """Returns ((cx, cy), size, is_open_palm)."""
    lm = hand.landmark
    size = max(_d(lm[0], lm[9]), _d(lm[5], lm[17]))
    cx = sum(lm[i].x for i in (0, 5, 9, 13, 17)) / 5.0
    cy = sum(lm[i].y for i in (0, 5, 9, 13, 17)) / 5.0
    is_open = all(
        _d(lm[0], lm[t]) > 1.1 * _d(lm[0], lm[p])
        for t, p in ((8, 6), (12, 10), (16, 14), (20, 18))
    )
    return (cx, cy), size, is_open


def _in_zone(c, z):
    return z[0] <= c[0] <= z[2] and z[1] <= c[1] <= z[3]


def _try_acquire(feats, cands, labs, now):
    z = LOCK_CFG["acquire_zone"]
    palm = LOCK_CFG["acquire_mode"] == "palm"
    pool = [
        i for i in cands
        if _in_zone(feats[i][0], z) and (feats[i][2] or not palm)
    ]
    if not pool:
        _s["acq_start"] = None
        _s["acq_center"] = None
        _s["acq_progress"] = 0.0
        return

    best = max(pool, key=lambda i: feats[i][1])
    center, size, _ = feats[best]
    prev = _s["acq_center"]
    same = (
        prev is not None
        and math.hypot(center[0] - prev[0], center[1] - prev[1]) < 0.10
        and abs(size - _s["acq_size"]) <= 0.30 * _s["acq_size"]
    )
    if not same or _s["acq_start"] is None:
        _s["acq_start"] = now
    _s["acq_center"], _s["acq_size"] = center, size

    hold = LOCK_CFG["acquire_hold_sec"] if palm else LOCK_CFG["auto_hold_sec"]
    elapsed = now - _s["acq_start"]
    _s["acq_progress"] = min(1.0, elapsed / hold)
    if elapsed >= hold:
        _s.update(
            state="LOCKED", size=size, center=center, last_seen=now, lock_time=now,
            slots={labs[best]: {"center": center, "vel": (0.0, 0.0), "seen": now}},
            await_release=True,
            acq_start=None, acq_center=None, acq_progress=0.0,
        )


def update(hands, labels=None, now=None):
    """
    hands:  list of MediaPipe hand landmarks seen this frame (may be empty).
    labels: matching list of "Left"/"Right" (optional; treated as "Right" if missing).
    Returns (index_of_hand_to_use_or_None, state), state in
    "OFF", "UNLOCKED", "LOCKED", "SEARCHING". The Right hand is preferred over the Left.
    """
    if now is None:
        now = time.time()

    if not LOCK_CFG["enabled"]:
        return None, "OFF"

    labs = list(labels) if labels else ["Right"] * len(hands)
    feats = [_features(h) for h in hands]
    cands = [i for i, f in enumerate(feats) if f[1] >= LOCK_CFG["min_hand_size"]]

    if _s["state"] == "UNLOCKED":
        _try_acquire(feats, cands, labs, now)
        return None, _s["state"]

    timeout = LOCK_CFG["search_timeout_sec"]
    tol = LOCK_CFG["size_tolerance"]
    z = LOCK_CFG["acquire_zone"]

    best = {}   # label -> (score, index)
    for i in cands:
        lab = labs[i]
        (cx, cy), size, _ = feats[i]
        ratio = size / _s["size"] if _s["size"] > 0 else 1.0
        if abs(ratio - 1.0) > tol:
            continue
        slot = _s["slots"].get(lab)
        if slot is not None and (now - slot["seen"]) <= timeout:
            dt = max(0.0, now - slot["seen"])
            lead = min(dt, 0.3)
            px = slot["center"][0] + slot["vel"][0] * lead
            py = slot["center"][1] + slot["vel"][1] * lead
            allowed = min(LOCK_CFG["jump_max"], LOCK_CFG["jump_base"] + LOCK_CFG["jump_growth_per_sec"] * dt)
            dist = math.hypot(cx - px, cy - py)
            if dist > allowed:
                continue
            score = dist / allowed + abs(ratio - 1.0) / tol
        else:
            if not _in_zone((cx, cy), z):
                continue
            score = 1.0 + abs(ratio - 1.0) / tol
        if lab not in best or score < best[lab][0]:
            best[lab] = (score, i)

    if not best:
        if now - _s["last_seen"] > timeout:
            reset()
            return None, "UNLOCKED"
        _s["state"] = "SEARCHING"
        return None, "SEARCHING"

    for lab, (_, i) in best.items():
        (cx, cy), size, _ = feats[i]
        slot = _s["slots"].get(lab)
        vel = (0.0, 0.0)
        if slot is not None:
            dt = now - slot["seen"]
            if 1e-3 < dt <= timeout:
                a = 0.3
                vx = max(-3.0, min(3.0, (cx - slot["center"][0]) / dt))
                vy = max(-3.0, min(3.0, (cy - slot["center"][1]) / dt))
                vel = (a * vx + (1 - a) * slot["vel"][0], a * vy + (1 - a) * slot["vel"][1])
        _s["slots"][lab] = {"center": (cx, cy), "vel": vel, "seen": now}
        _s["size"] = 0.9 * _s["size"] + 0.1 * size

    _s["last_seen"] = now
    _s["state"] = "LOCKED"
    pick = best.get("Right") or best.get("Left") or next(iter(best.values()))
    idx = pick[1]
    _s["center"] = feats[idx][0]

    if _s["await_release"]:
        if feats[idx][2] and (now - _s["lock_time"]) < LOCK_CFG["post_lock_max_sec"]:
            return None, "LOCKED"          # still showing the locking palm
        _s["await_release"] = False
    return idx, "LOCKED"


def get_status(now=None):
    """For the HUD: state, acquire progress 0..1, seconds left while searching, centre."""
    if now is None:
        now = time.time()
    left = 0.0
    if _s["state"] == "SEARCHING":
        left = max(0.0, LOCK_CFG["search_timeout_sec"] - (now - _s["last_seen"]))
    return {
        "state": _s["state"] if LOCK_CFG["enabled"] else "OFF",
        "acquire_progress": _s["acq_progress"],
        "search_left": left,
        "center": _s["center"] if _s["state"] != "UNLOCKED" else None,
        "size": _s["size"],
        "await_release": _s["await_release"],
    }


def draw_hud(frame):
    """Draws the lock state on the camera frame (cv2 is imported only here)."""
    import cv2
    st = get_status()
    if st["state"] == "OFF":
        return
    h, w = frame.shape[:2]
    white, muted, amber, ok = (236, 236, 236), (160, 160, 160), (88, 164, 224), (115, 191, 111)
    font = cv2.FONT_HERSHEY_SIMPLEX

    if st["state"] == "UNLOCKED":
        cv2.putText(frame, "Show an open palm to take control", (12, h - 18), font, 0.55, white, 1, cv2.LINE_AA)
        p = st["acquire_progress"]
        if p > 0:
            cv2.rectangle(frame, (12, h - 12), (12 + int(220 * p), h - 7), amber, -1)
    elif st["state"] == "SEARCHING":
        cv2.putText(frame, f"Hand lost  {st['search_left']:.1f}s", (12, h - 18), font, 0.55, amber, 1, cv2.LINE_AA)
    else:
        cx, cy = st["center"]
        r = max(18, int(st["size"] * w * 0.8))
        cv2.circle(frame, (int(cx * w), int(cy * h)), r, ok, 1, cv2.LINE_AA)
        txt = "Locked - lower your hand" if st["await_release"] else "Locked"
        cv2.putText(frame, txt, (12, h - 18), font, 0.5, muted if not st["await_release"] else white, 1, cv2.LINE_AA)


# ---------------------------------------------------------------- self-test
def _selftest():
    from types import SimpleNamespace as NS

    def fake(cx, cy, size, open_=True):
        lm = [NS(x=cx, y=cy, z=0.0) for _ in range(21)]
        lm[0] = NS(x=cx, y=cy + size, z=0.0)
        lm[9] = NS(x=cx, y=cy, z=0.0)
        lm[5] = NS(x=cx - 0.4 * size, y=cy, z=0.0)
        lm[17] = NS(x=cx + 0.4 * size, y=cy, z=0.0)
        lm[13] = NS(x=cx + 0.15 * size, y=cy, z=0.0)
        for (tip, pip), dx in zip(((8, 6), (12, 10), (16, 14), (20, 18)), (-0.3, 0.0, 0.2, 0.4)):
            lm[pip] = NS(x=cx + dx * size, y=cy - 0.4 * size, z=0.0)
            lm[tip] = NS(x=cx + dx * size, y=cy - (0.9 if open_ else 0.05) * size, z=0.0)
        return NS(landmark=lm)

    def run(seconds, frame_fn, t0, fps=30):
        out = None
        for k in range(int(seconds * fps)):
            t = t0 + k / fps
            items = frame_fn(t)
            out = update([h for h, _ in items], [l for _, l in items], now=t)
        return out, t0 + seconds

    reset()
    owner = lambda open_=True: (fake(0.5, 0.5, 0.15, open_), "Right")
    far_friend = (fake(0.9, 0.3, 0.07), "Right")           # far away, small
    near_friend = (fake(0.85, 0.3, 0.15), "Right")         # same size, across the frame
    t = 0.0

    # 1. A far, small hand alone never locks
    (idx, st), t = run(1.5, lambda t: [far_friend], t)
    assert st == "UNLOCKED", st

    # 2. Owner holds an open palm and locks; the locking palm must not control or click
    (idx, st), t = run(1.2, lambda t: [owner()], t)
    assert st == "LOCKED" and idx is None, (st, idx)
    (idx, st), t = run(0.5, lambda t: [owner()], t)
    assert idx is None, idx
    # ...as soon as the palm closes, control starts
    (idx, st), t = run(0.2, lambda t: [owner(False)], t)
    assert idx == 0 and st == "LOCKED", (idx, st)
    (idx, st), t = run(0.3, lambda t: [owner()], t)
    assert idx == 0, idx

    # 3. A same-size friend hand elsewhere does not steal control while the owner is visible
    (idx, st), t = run(0.5, lambda t: [near_friend, owner()], t)
    assert idx == 1, idx

    # 4. Owner lost: a far small hand and a same-size hand across the frame are both ignored
    (idx, st), t = run(1.0, lambda t: [far_friend], t)
    assert idx is None and st == "SEARCHING", (idx, st)
    (idx, st), t = run(0.3, lambda t: [near_friend], t)
    assert idx is None, idx

    # 5. Owner returns near where they were: control resumes
    (idx, st), t = run(0.3, lambda t: [(fake(0.55, 0.5, 0.15), "Right")], t)
    assert idx == 0 and st == "LOCKED", (idx, st)

    # 6. Owner drops the right hand and uses the LEFT hand (mode switch): accepted by size
    (idx, st), t = run(0.6, lambda t: [], t)
    assert st == "SEARCHING", st
    (idx, st), t = run(0.3, lambda t: [(fake(0.3, 0.6, 0.14), "Left")], t)
    assert idx == 0 and st == "LOCKED", (idx, st)

    # 7. Everyone gone: the lock releases after the timeout
    (idx, st), t = run(3.5, lambda t: [], t)
    assert st == "UNLOCKED", st

    # 8. A closed fist does not acquire in palm mode
    (idx, st), t = run(1.5, lambda t: [owner(False)], t)
    assert st == "UNLOCKED", st

    # 9. Disabled gate hands control back to the caller
    configure({"enabled": False})
    assert update([owner()[0]], ["Right"], now=t)[1] == "OFF"
    configure({"enabled": True})
    reset()

    print("hand_lock self-test: all checks passed")


if __name__ == "__main__":
    _selftest()