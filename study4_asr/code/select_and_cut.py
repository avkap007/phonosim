"""Study 4, step 1: choose word tokens from L2-ARCTIC and cut them into 16 kHz clips.

Runs where the corpus zips are (stdlib only, Python 3.10: wave, audioop, zipfile).
    python3 select_and_cut.py <l2arctic_release_v5.0 dir> <out dir>
Writes <out>/tokens.csv and <out>/clips.zip (one wav per token). No recognition here.
"""
import audioop, csv, glob, io, os, random, re, sys, wave, zipfile
from collections import defaultdict

SEED = 2026
CAP_PER_TYPE = 3          # max tokens of one word type per speaker, per set
PAD = 0.05                # seconds of context kept on each side of the word
MIN_DUR = 0.08            # words shorter than this are dropped
SR_OUT = 16000

L1 = {"ABA": "Arabic", "SKA": "Arabic", "YBAA": "Arabic", "ZHAA": "Arabic",
      "BWC": "Mandarin", "LXC": "Mandarin", "NCC": "Mandarin", "TXHC": "Mandarin",
      "ASI": "Hindi", "RRBI": "Hindi", "SVBI": "Hindi", "TNI": "Hindi",
      "HJK": "Korean", "HKK": "Korean", "YDCK": "Korean", "YKWK": "Korean",
      "EBVS": "Spanish", "ERMS": "Spanish", "MBMPS": "Spanish", "NJS": "Spanish",
      "HQTV": "Vietnamese", "PNV": "Vietnamese", "THV": "Vietnamese", "TLV": "Vietnamese"}


def tiers(txt):
    out = {}
    for blk in re.split(r"item \[\d+\]:", txt)[1:]:
        name = re.search(r'name = "(.*?)"', blk).group(1)
        iv = re.findall(r'xmin = ([\d.]+)\s+xmax = ([\d.]+)\s+text = "(.*?)"', blk)
        out[name] = [(float(a), float(b), t) for a, b, t in iv]
    return out


def words_of(tg):
    """(start, end, word, [ARPAbet phones without stress, except AH0 kept as AH0])."""
    T = tiers(tg)
    out = []
    for a, b, w in T.get("words", []):
        if not w or w.lower() in ("sil", "sp", "spn"):
            continue
        ph = []
        for x, y, p in T.get("phones", []):
            if x >= a - 1e-6 and y <= b + 1e-6 and p and p.lower() not in ("sil", "sp", "spn"):
                p = p.split(",")[0].strip().upper()
                p = "AH0" if p == "AH0" else re.sub(r"\d", "", p)
                ph.append(p)
        if ph and b - a >= MIN_DUR:
            out.append((a, b, w.lower(), ph))
    return out


def length_bin(n):
    return min(n, 6)


def main(root, out):
    os.makedirs(out, exist_ok=True)
    rng = random.Random(SEED)
    rows = []
    zout = zipfile.ZipFile(os.path.join(out, "clips.zip"), "w", zipfile.ZIP_STORED)
    for z in sorted(glob.glob(os.path.join(root, "*.zip"))):
        spk = os.path.basename(z)[:-4]
        if spk not in L1:
            continue
        with zipfile.ZipFile(z) as Z:
            names = set(Z.namelist())
            cand = {"vw": [], "control": []}
            for n in sorted(x for x in names if "/textgrid/" in x and x.endswith(".TextGrid")):
                utt = os.path.basename(n)[:-9]
                for a, b, w, ph in words_of(Z.read(n).decode("utf-8", "ignore")):
                    s = "vw" if any(p in ("V", "W") for p in ph) else "control"
                    cand[s].append((utt, a, b, w, ph))
            # v/w set: up to CAP tokens per word type, chosen at random
            chosen = []
            by_type = defaultdict(list)
            for c in cand["vw"]:
                by_type[c[3]].append(c)
            for w in sorted(by_type):
                lst = by_type[w][:]
                rng.shuffle(lst)
                chosen += [("vw", c) for c in lst[:CAP_PER_TYPE]]
            # control set: same number per length bin, same cap per type
            need = defaultdict(int)
            for _, c in chosen:
                need[length_bin(len(c[4]))] += 1
            pool = defaultdict(lambda: defaultdict(list))
            for c in cand["control"]:
                pool[length_bin(len(c[4]))][c[3]].append(c)
            for lb, k in sorted(need.items()):
                types = sorted(pool[lb])
                rng.shuffle(types)
                picked = []
                for w in types:
                    lst = pool[lb][w][:]
                    rng.shuffle(lst)
                    picked += lst[:CAP_PER_TYPE]
                    if len(picked) >= k:
                        break
                chosen += [("control", c) for c in picked[:k]]
            # cut clips
            wav_cache = {}
            for s, (utt, a, b, w, ph) in chosen:
                wn = f"{spk}/wav/{utt}.wav"
                if wn not in names:
                    continue
                if wn not in wav_cache:
                    wav_cache.clear()
                    with wave.open(io.BytesIO(Z.read(wn))) as r:
                        wav_cache[wn] = (r.getframerate(), r.getsampwidth(), r.getnchannels(),
                                         r.readframes(r.getnframes()))
                sr, sw, nc, data = wav_cache[wn]
                i0 = max(0, int((a - PAD) * sr)) * sw * nc
                i1 = min(len(data), int((b + PAD) * sr) * sw * nc)
                seg = data[i0:i1]
                if nc > 1:
                    seg = audioop.tomono(seg, sw, 0.5, 0.5)
                seg, _ = audioop.ratecv(seg, sw, 1, sr, SR_OUT, None)
                clip = f"{spk}_{utt}_{a:.3f}.wav"
                buf = io.BytesIO()
                with wave.open(buf, "wb") as wout:
                    wout.setnchannels(1); wout.setsampwidth(sw); wout.setframerate(SR_OUT)
                    wout.writeframes(seg)
                zout.writestr(clip, buf.getvalue())
                rows.append({"clip": clip, "speaker": spk, "l1": L1[spk], "utt": utt, "word": w,
                             "set": s, "start": f"{a:.3f}", "end": f"{b:.3f}", "arpabet": " ".join(ph)})
        print(spk, sum(r["speaker"] == spk for r in rows), flush=True)
    zout.close()
    with open(os.path.join(out, "tokens.csv"), "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0]))
        wr.writeheader()
        wr.writerows(rows)
    print("tokens", len(rows))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
