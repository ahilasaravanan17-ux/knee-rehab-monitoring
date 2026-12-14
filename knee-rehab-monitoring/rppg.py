"""Remote photoplethysmography (rPPG): POS and CHROM pulse extraction + spectral BPM and quality estimate.
Pure NumPy/SciPy (no OpenCV), reusable and independent of the pose pipeline."""
import numpy as np
from scipy import signal

BAND = (0.7, 3.0)   # 42-180 BPM

def resample(t, arr, fs=30.0):
    t, arr = np.asarray(t, float), np.asarray(arr, float)
    o = np.argsort(t); t, arr = t[o], arr[o]
    keep = np.concatenate(([True], np.diff(t) > 1e-4)); t, arr = t[keep], arr[keep]
    tt = np.arange(t[0], t[-1], 1.0 / fs)
    return tt, np.stack([np.interp(tt, t, arr[:, i]) for i in range(arr.shape[1])], 1)

def _bp(x, fs):
    b, a = signal.butter(3, [BAND[0] / (fs / 2), BAND[1] / (fs / 2)], "band")
    return signal.filtfilt(b, a, signal.detrend(x))

def pos(rgb, fs):                       # Wang et al. 2017, 1.6 s sliding window, overlap-add
    N, L = len(rgb), int(round(1.6 * fs)); H = np.zeros(N)
    P = np.array([[0, 1, -1], [-2, 1, 1]])
    for n in range(L - 1, N):
        m = n - L + 1; C = rgb[m:n + 1].T; S = P @ (C / (C.mean(1, keepdims=True) + 1e-9))
        h = S[0] + S[0].std() / (S[1].std() + 1e-9) * S[1]; H[m:n + 1] += h - h.mean()
    return _bp(H, fs)

def chrom(rgb, fs):                     # de Haan & Jeanne 2013
    Cn = rgb / (rgb.mean(0, keepdims=True) + 1e-9)
    Xf = _bp(3 * Cn[:, 0] - 2 * Cn[:, 1], fs); Yf = _bp(1.5 * Cn[:, 0] + Cn[:, 1] - 1.5 * Cn[:, 2], fs)
    return Xf - Xf.std() / (Yf.std() + 1e-9) * Yf

def peak_quality(x, fs):
    """(BPM, quality). quality = power near the peak (+2nd harmonic) / total in-band power."""
    n = int(min(len(x), 15 * fs))
    f, p = signal.welch(x, fs, nperseg=n, noverlap=int(n * .75), nfft=4096)
    m = (f >= BAND[0]) & (f <= BAND[1]); f, p = f[m], p[m]
    f0 = f[int(np.argmax(p))]
    sig = p[np.abs(f - f0) <= .12].sum() + p[np.abs(f - 2 * f0) <= .12].sum()
    return float(f0 * 60), float(min(sig / (p.sum() + 1e-12), 1.0))

def clean(x, ref, fs):
    """Cancel common-mode illumination (room-light flicker, auto-exposure) using a background reference patch."""
    Cn, Rn, beta = x / (x.mean(0) + 1e-9), ref / (ref.mean(0) + 1e-9), np.zeros(3)
    for c in range(3):
        xf, rf = _bp(Cn[:, c], fs), _bp(Rn[:, c], fs)
        beta[c] = np.clip(xf @ rf / (rf @ rf + 1e-12), 0, 1.5)
    return x.mean(0) * (Cn - beta * (Rn - 1)), beta

def _try(x, fs, min_q, max_diff, halves, ref_bpm, ref_q, agree_q=None):
    e, res = int(fs), {}
    for name, fn in (("POS", pos), ("CHROM", chrom)):
        s = fn(x, fs)[e:-e]; bpm, q = peak_quality(s, fs); res[name] = dict(bpm=bpm, q=q, s=s)
    best = max(res, key=lambda k: res[k]["q"]); bpm, q, s = res[best]["bpm"], res[best]["q"], res[best]["s"]
    out = dict(ok=False, bpm=bpm, quality=q, method=best, snr_db=float(10 * np.log10(q / (1 - q + 1e-9))),
               pos_bpm=round(res["POS"]["bpm"], 1), chrom_bpm=round(res["CHROM"]["bpm"], 1))
    if halves:
        h = len(s) // 2; out["diff"] = abs(peak_quality(s[:h], fs)[0] - peak_quality(s[h:], fs)[0])
    agree = (agree_q is not None and min(res["POS"]["q"], res["CHROM"]["q"]) >= agree_q and abs(res["POS"]["bpm"] - res["CHROM"]["bpm"]) <= 3)
    out["agree"] = agree
    if q < min_q and not agree: out["status"] = "low_quality"
    elif halves and out["diff"] > max_diff: out["status"] = "unstable"
    elif not (BAND[0] * 60 + 2 <= bpm <= BAND[1] * 60 - 2): out["status"] = "unstable"
    elif min(res["POS"]["q"], res["CHROM"]["q"]) >= .30 and abs(res["POS"]["bpm"] - res["CHROM"]["bpm"]) > 6: out["status"] = "unstable"
    elif ref_bpm is not None and ref_q >= .30 and abs(bpm - ref_bpm) <= 8: out["status"] = "interference"   # same rhythm as the room light
    else: out["ok"], out["status"] = True, "success"
    return out

def estimate(t, rgb, ref=None, fs=30.0, min_q=.40, max_diff=8.0, halves=True, agree_q=None):
    """t: seconds, rgb: Nx3 skin colour, ref: optional Nx3 background colour (same samples).
    Tries the raw skin signal and a background-corrected one; a reading is accepted only if it passes every check."""
    cols = np.asarray(rgb, float) if ref is None else np.hstack([np.asarray(rgb, float), np.asarray(ref, float)])
    tt, X = resample(t, cols, fs)
    if len(tt) < fs * 12: return dict(ok=False, status="insufficient_duration")
    x, e, diag, rb, rq = X[:, :3], int(fs), {}, None, None
    if ref is not None:
        rb, rq = peak_quality(_bp(X[:, 4] / (X[:, 4].mean() + 1e-9), fs)[e:-e], fs); diag.update(ref_bpm=round(rb, 1), ref_q=round(rq, 2))
    out = _try(x, fs, min_q, max_diff, halves, rb, rq, agree_q); diag["raw"] = dict(bpm=round(out["bpm"], 1), q=round(out["quality"], 2), status=out["status"])
    if not out["ok"] and ref is not None:
        xc, beta = clean(x, X[:, 3:], fs); alt = _try(xc, fs, min_q, max_diff, halves, rb, rq, agree_q)
        diag["cleaned"] = dict(bpm=round(alt["bpm"], 1), q=round(alt["quality"], 2), status=alt["status"], beta=[round(float(v), 2) for v in beta])
        if alt["ok"] or alt["quality"] > out["quality"]: out = alt
    diag.update(pos_bpm=out["pos_bpm"], chrom_bpm=out["chrom_bpm"], method=out["method"])
    diag.update(q=round(out["quality"], 2), diff=round(out.get("diff", 0.0), 1), agree=bool(out.get("agree")), reason=out["status"])
    out["diag"] = diag; return out
