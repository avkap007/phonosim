"""Study 4, step 3: match recogniser output to a closed vocabulary under three cost schemes,
then run the frozen tests.

    python3 score.py <tokens.csv> <recog.csv> <hindi_inventory_v2.yaml> <out dir>
"""
import csv, itertools, json, os, re, sys, unicodedata
from collections import Counter, defaultdict
import numpy as np
import panphon
import yaml

SCALE = 6.0      # substitution cost = min(1, differing features / SCALE)
INDEL = 1.0
SEED = 2026
ARPA = {"AA": ["ɑ"], "AE": ["æ"], "AH": ["ʌ"], "AH0": ["ə"], "AO": ["ɔ"], "AW": ["a", "ʊ"],
        "AY": ["a", "ɪ"], "EH": ["ɛ"], "ER": ["ɜ", "ɹ"], "EY": ["e", "ɪ"], "IH": ["ɪ"], "IY": ["i"],
        "OW": ["o", "ʊ"], "OY": ["ɔ", "ɪ"], "UH": ["ʊ"], "UW": ["u"],
        "B": ["b"], "CH": ["t͡ʃ"], "D": ["d"], "DH": ["ð"], "F": ["f"], "G": ["ɡ"], "HH": ["h"],
        "JH": ["d͡ʒ"], "K": ["k"], "L": ["l"], "M": ["m"], "N": ["n"], "NG": ["ŋ"], "P": ["p"],
        "R": ["ɹ"], "S": ["s"], "SH": ["ʃ"], "T": ["t"], "TH": ["θ"], "V": ["v"], "W": ["w"],
        "Y": ["j"], "Z": ["z"], "ZH": ["ʒ"]}
ft = panphon.FeatureTable()


def norm(p):
    return p.replace("ː", "").replace("g", "ɡ")


def vec(p):
    v = ft.word_to_vector_list(p, numeric=True)
    if not v:
        base = "".join(c for c in unicodedata.normalize("NFD", p) if not unicodedata.combining(c))
        v = ft.word_to_vector_list(base, numeric=True)
    return np.array(v[0]) if v else None


def build_costs(phones, hindi):
    """Substitution cost matrices for the three schemes over the phone list."""
    n = len(phones)
    V = [vec(p) for p in phones]
    H = [vec(hindi.get(p, p)) for p in phones]
    C = {k: np.ones((n, n)) for k in ("uniform", "panphon", "hindi")}
    for i in range(n):
        for j in range(n):
            if phones[i] == phones[j]:
                for k in C:
                    C[k][i, j] = 0.0
                continue
            if V[i] is not None and V[j] is not None:
                C["panphon"][i, j] = min(1.0, np.sum(V[i] != V[j]) / SCALE)
            if H[i] is not None and H[j] is not None:
                C["hindi"][i, j] = min(1.0, np.sum(H[i] != H[j]) / SCALE)
    return C


def edit_all(rec, lex_ids, lex_len, S):
    """Weighted edit distance from one recognised string to every lexicon entry (vectorised)."""
    K, L = lex_ids.shape
    n = len(rec)
    prev = np.tile(np.arange(L + 1, dtype=float) * INDEL, (K, 1))
    for i in range(1, n + 1):
        cur = np.empty_like(prev)
        cur[:, 0] = i * INDEL
        sub = S[rec[i - 1]][lex_ids]            # K x L (padding column costs ignored below)
        for j in range(1, L + 1):
            cur[:, j] = np.minimum(np.minimum(prev[:, j] + INDEL, cur[:, j - 1] + INDEL),
                                   prev[:, j - 1] + sub[:, j - 1])
        prev = cur
    return prev[np.arange(K), lex_len]


def main(tok_csv, rec_csv, yml, out):
    os.makedirs(out, exist_ok=True)
    hindi = {k: v["hindi"] for k, v in yaml.safe_load(open(yml, encoding="utf-8"))["english_to_hindi"].items()}
    toks = list(csv.DictReader(open(tok_csv, encoding="utf-8")))
    rec = {r["clip"]: r["phones"].split() for r in csv.DictReader(open(rec_csv, encoding="utf-8"))}
    # canonical pronunciation per word type: its most common alignment
    prons = defaultdict(Counter)
    for t in toks:
        prons[t["word"]][t["arpabet"]] += 1
    lex = sorted(prons)
    lex_ipa = [[q for a in prons[w].most_common(1)[0][0].split() for q in ARPA[a]] for w in lex]
    phones = sorted({p for s in lex_ipa for p in s} | {norm(p) for r in rec.values() for p in r})
    pid = {p: i for i, p in enumerate(phones)}
    C = build_costs(phones, hindi)
    L = max(len(s) for s in lex_ipa)
    lex_ids = np.zeros((len(lex), L), dtype=int)
    for k, s in enumerate(lex_ipa):
        lex_ids[k, :len(s)] = [pid[p] for p in s]
    lex_len = np.array([len(s) for s in lex_ipa])
    widx = {w: k for k, w in enumerate(lex)}
    rows = []
    for t in toks:
        r = [pid[norm(p)] for p in rec.get(t["clip"], [])]
        row = {k: t[k] for k in ("clip", "speaker", "l1", "word", "set")}
        row["recognised"] = " ".join(rec.get(t["clip"], []))
        for scheme, S in C.items():
            d = edit_all(r, lex_ids, lex_len, S)
            best = np.flatnonzero(np.isclose(d, d.min()))
            hit = widx[t["word"]] in best
            row[f"{scheme}_frac"] = (1.0 / len(best)) if hit else 0.0   # expected accuracy, random tie-break
            row[f"{scheme}_strict"] = int(hit and len(best) == 1)
            row[f"{scheme}_top"] = lex[best[0]]
        rows.append(row)
    with open(os.path.join(out, "scored.csv"), "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0])); wr.writeheader(); wr.writerows(rows)

    res = {"n_tokens": len(rows), "n_lexicon": len(lex), "settings": {"SCALE": SCALE, "INDEL": INDEL}}
    spk_l1 = {r["speaker"]: r["l1"] for r in rows}
    speakers = sorted(spk_l1)

    def acc(sel, scheme, kind="frac"):
        x = [r[f"{scheme}_{kind}"] for r in rows if sel(r)]
        return float(np.mean(x)) if x else float("nan"), len(x)

    # Descriptive accuracy table
    tab = {}
    for g in sorted(set(spk_l1.values())):
        for s in ("vw", "control"):
            tab[f"{g}|{s}"] = {sch: acc(lambda r: r["l1"] == g and r["set"] == s, sch)[0]
                               for sch in ("uniform", "panphon", "hindi")}
            tab[f"{g}|{s}"]["n"] = acc(lambda r: r["l1"] == g and r["set"] == s, "uniform")[1]
    res["accuracy"] = tab

    # H1: Hindi speakers, v/w words, hindi vs panphon (exact McNemar on strict outcomes)
    from scipy.stats import binomtest
    hv = [r for r in rows if r["l1"] == "Hindi" and r["set"] == "vw"]
    b = sum(1 for r in hv if r["hindi_strict"] and not r["panphon_strict"])
    c = sum(1 for r in hv if r["panphon_strict"] and not r["hindi_strict"])
    res["H1"] = {"gain_frac": acc(lambda r: r["l1"] == "Hindi" and r["set"] == "vw", "hindi")[0]
                 - acc(lambda r: r["l1"] == "Hindi" and r["set"] == "vw", "panphon")[0],
                 "hindi_only_correct": b, "panphon_only_correct": c,
                 "p_one_sided": binomtest(b, b + c, 0.5, alternative="greater").pvalue if b + c else None,
                 "per_speaker_gain": {s: acc(lambda r: r["speaker"] == s and r["set"] == "vw", "hindi")[0]
                                      - acc(lambda r: r["speaker"] == s and r["set"] == "vw", "panphon")[0]
                                      for s in speakers if spk_l1[s] == "Hindi"}}

    # H2: is the gain specific to Hindi speakers? exact permutation of the Hindi label over speakers
    gain = {s: acc(lambda r: r["speaker"] == s and r["set"] == "vw", "hindi")[0]
            - acc(lambda r: r["speaker"] == s and r["set"] == "vw", "panphon")[0] for s in speakers}
    def stat(grp):
        return np.mean([gain[s] for s in grp]) - np.mean([gain[s] for s in speakers if s not in grp])
    true = [s for s in speakers if spk_l1[s] == "Hindi"]
    obs = stat(true)
    perm = [stat(g) for g in itertools.combinations(speakers, len(true))]
    res["H2"] = {"stat": obs, "p_one_sided": float(np.mean([p >= obs - 1e-12 for p in perm])),
                 "n_perm": len(perm), "gain_by_speaker": gain}

    # H3: control words for Hindi speakers, hindi vs panphon (speaker-cluster bootstrap)
    rng = np.random.default_rng(SEED)
    by_s = {s: [r["hindi_frac"] - r["panphon_frac"] for r in rows if r["speaker"] == s and r["set"] == "control"]
            for s in true}
    boots = []
    for _ in range(2000):
        ss = rng.choice(true, len(true))
        vals = np.concatenate([rng.choice(by_s[s], len(by_s[s])) for s in ss])
        boots.append(vals.mean())
    res["H3"] = {"diff": float(np.mean(np.concatenate([by_s[s] for s in true]))),
                 "ci95": [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))]}

    # Secondary: recogniser audit. Among v/w words with exactly one of V or W, how often does the
    # recognised string contain the partner glide/fricative and not the target?
    aud = {}
    for g in sorted(set(spk_l1.values())):
        n = k = 0
        for t, r in zip(toks, rows):
            a = t["arpabet"].split()
            if r["l1"] != g or r["set"] != "vw" or (("V" in a) == ("W" in a)):
                continue
            tgt, par = ("v", "w") if "V" in a else ("w", "v")
            rp = [norm(p) for p in r["recognised"].split()]
            n += 1
            k += int(par in rp and tgt not in rp)
        aud[g] = {"n": n, "partner_only_rate": k / n if n else None}
    res["audit_vw_swap"] = aud
    json.dump(res, open(os.path.join(out, "results.json"), "w"), indent=1, default=float)
    print(json.dumps({k: res[k] for k in ("n_tokens", "n_lexicon", "H1", "H2", "H3", "audit_vw_swap")},
                     indent=1, default=float))


if __name__ == "__main__":
    main(*sys.argv[1:5])
