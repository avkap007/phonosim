"""Study 4, step 2: run Allosaurus (English phone inventory) on every clip.

    python3 recognise.py <clips.zip> <recog.csv>
Allosaurus model: the package's "latest" pretrained universal model (uni2005),
restricted to its English phone inventory (lang_id="eng"). Output: clip, phones.
"""
import csv, os, sys, tempfile, zipfile
from allosaurus.app import read_recognizer


def main(zpath, out):
    m = read_recognizer()
    done = set()
    if os.path.exists(out):
        with open(out, encoding="utf-8") as f:
            done = {r["clip"] for r in csv.DictReader(f)}
    new = not done
    with zipfile.ZipFile(zpath) as Z, open(out, "a", newline="", encoding="utf-8") as f, \
            tempfile.TemporaryDirectory() as tmp:
        wr = csv.writer(f)
        if new:
            wr.writerow(["clip", "phones"])
        for i, n in enumerate(Z.namelist()):
            if n in done:
                continue
            p = os.path.join(tmp, "x.wav")
            with open(p, "wb") as g:
                g.write(Z.read(n))
            wr.writerow([n, m.recognize(p, "eng")])
            if i % 1000 == 0:
                f.flush(); print(i, flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
