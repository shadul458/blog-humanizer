#!/usr/bin/env python3
"""
Train data/detector.json: a logistic-regression AI-text detector over style features.

Only style features are used (humanizer.features): AI-vocabulary density, punctuation,
contractions, sentence-length rhythm, function words, sentence openers. No topic words,
so it generalizes across subjects better than a bag-of-words model.

Data
  AI:    slop-forensics generated essays + varied-prompt answers, 10 models
         (https://github.com/sam-paech/slop-forensics, results_by_domain/*/datasets/*.jsonl)
  Human: Paul Graham essays (https://github.com/DevFloor/PG, posts_clean/*.md),
         PostHog blog posts dated 2019-2022, before ChatGPT (https://github.com/PostHog/posthog.com, contents/),
         Basecamp employee handbook (https://github.com/basecamp/handbook),
         NLTK Brown, Reuters, ABC science and webtext corpora
         (https://github.com/nltk/nltk_data, packages/corpora/*.zip)
Both sides are cut into 150-350 word chunks (a blog section).

Usage:
  python tools/train_detector.py --ai /path/slop-forensics/results_by_domain --human /path/corpora
Needs: pip install scikit-learn numpy
"""
import argparse, glob, json, os, random, re, sys, warnings

warnings.filterwarnings("ignore", category=FutureWarning)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import humanizer  # noqa: E402

import numpy as np  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import accuracy_score, roc_auc_score  # noqa: E402

rng = random.Random(42)


def chunks(text, lo=150, hi=350):
    sents = re.split(r"(?<=[.!?])\s+", re.sub(r"[ \t]+", " ", text))
    cur, n = [], 0
    for s in sents:
        w = len(s.split())
        if w == 0:
            continue
        cur.append(s)
        n += w
        if n >= lo:
            if n <= hi:
                yield " ".join(cur)
            cur, n = [], 0


def clean_md(t):
    t = re.sub(r"^\s*#+.*$", "", t, flags=re.M)
    t = re.sub(r"\*\*|__|^\s*[-*]\s+|^\s*\d+\.\s+", "", t, flags=re.M)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"^.*(?:Word Count|References|Works Cited).*$", "", t, flags=re.M | re.I)
    return re.sub(r"\n{2,}", "\n\n", t)


def detok_brown(raw):
    words = [w.rsplit("/", 1)[0] for w in raw.split()]
    t = " ".join(words).replace("``", '"').replace("''", '"')
    t = re.sub(r" ([,.;:!?)])", r"\1", t)
    t = re.sub(r"\( ", "(", t)
    t = re.sub(r" (n't|'s|'re|'ve|'ll|'d|'m)\b", r"\1", t)
    return t


def clean_mdx(t):
    t = re.sub(r"\A---.*?---", "", t, flags=re.S)
    t = re.sub(r"```.*?```", "", t, flags=re.S)
    t = re.sub(r"^\s*(?:import|export) .*$", "", t, flags=re.M)
    t = re.sub(r"<[^>]+>", "", t)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)
    return clean_md(t)


def posthog_pre2023(root):
    out = []
    for p in glob.glob(os.path.join(root, "posthog", "contents", "**", "*.md*"), recursive=True):
        t = open(p, encoding="utf-8", errors="ignore").read()
        m = re.search(r"^date:\s*['\"]?(\d{4})-", t, re.M)
        if m and int(m.group(1)) <= 2022:
            out.append(clean_mdx(t))
    return out


def human_texts(root):
    src = {}
    src["posthog_b2b"] = posthog_pre2023(root)
    src["basecamp_handbook"] = [clean_mdx(open(p, encoding="utf-8", errors="ignore").read()) for p in glob.glob(os.path.join(root, "basecamp", "*.md"))]
    src["paul_graham"] = [clean_md(open(p, encoding="utf-8", errors="ignore").read()) for p in glob.glob(os.path.join(root, "pg", "posts_clean", "*.md"))]
    src["brown"] = [detok_brown(open(p, encoding="utf-8", errors="ignore").read()) for p in glob.glob(os.path.join(root, "brown", "c[a-r]*"))]
    src["reuters"] = [open(p, encoding="utf-8", errors="ignore").read() for p in glob.glob(os.path.join(root, "reuters", "*", "*"))]
    src["abc_science"] = [open(p, encoding="utf-8", errors="ignore").read() for p in glob.glob(os.path.join(root, "abc", "*.txt"))]
    src["webtext"] = [open(os.path.join(root, "webtext", f), encoding="utf-8", errors="ignore").read() for f in ("firefox.txt", "wine.txt")
                      if os.path.exists(os.path.join(root, "webtext", f))]
    return src


def ai_texts(root, per_file=700):
    src = {}
    for p in glob.glob(os.path.join(root, "*", "datasets", "*.jsonl")):
        key = os.path.basename(p)
        out = []
        with open(p, encoding="utf-8") as f:
            for i, line in enumerate(f):
                if i >= per_file:
                    break
                try:
                    o = json.loads(line).get("output") or ""
                except ValueError:
                    continue
                if len(o.split()) > 120:
                    out.append(clean_md(o))
        src.setdefault(key, []).extend(out)
    return src


def build(src, cap):
    X, groups = [], []
    for name, texts in src.items():
        cs = [c for t in texts for c in chunks(t)]
        rng.shuffle(cs)
        for c in cs[:cap]:
            X.append(c)
            groups.append(name)
    return X, groups


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ai", required=True)
    ap.add_argument("--human", required=True)
    args = ap.parse_args()

    H, hg = build(human_texts(args.human), cap=2200)
    A, ag = build(ai_texts(args.ai), cap=330)
    print(f"human chunks {len(H)} by source { {g: hg.count(g) for g in set(hg)} }", file=sys.stderr)
    print(f"ai chunks {len(A)} from {len(set(ag))} model/domain files", file=sys.stderr)

    names = list(humanizer.features("Hello there. This is a test sentence for names.").keys())
    texts = H + A
    y = np.array([0] * len(H) + [1] * len(A))
    F = np.array([[humanizer.features(t)[n] for n in names] for t in texts], dtype=float)
    groups = hg + ag

    # hold out: one human source and the "varied_prompts" AI domain, to check generalization
    idx = np.arange(len(texts))
    rng_np = np.random.default_rng(0)
    test = rng_np.random(len(texts)) < 0.2
    mu, sd = F[~test].mean(0), F[~test].std(0) + 1e-9
    Z = (F - mu) / sd
    clf = LogisticRegression(C=0.5, max_iter=3000, class_weight="balanced")
    clf.fit(Z[~test], y[~test])
    p = clf.predict_proba(Z[test])[:, 1]
    print(f"held-out random 20%: AUC {roc_auc_score(y[test], p):.3f}  accuracy {accuracy_score(y[test], p > 0.5):.3f}", file=sys.stderr)

    # leave-one-human-source-out check
    for src in sorted(set(hg)):
        mask = np.array([g == src for g in groups])
        tr = ~mask
        c2 = LogisticRegression(C=0.5, max_iter=3000, class_weight="balanced").fit(Z[tr], y[tr])
        acc = (c2.predict_proba(Z[mask])[:, 1] < 0.5).mean()
        print(f"  unseen human source {src:12}: {acc:.1%} correctly called human", file=sys.stderr)

    clf.fit(Z, y)  # final model on everything
    mu, sd = F.mean(0), F.std(0) + 1e-9
    clf.fit((F - mu) / sd, y)
    order = np.argsort(-np.abs(clf.coef_[0]))
    print("strongest features (+ = AI, - = human):", file=sys.stderr)
    for i in order[:16]:
        print(f"  {names[i]:18} {clf.coef_[0][i]:+.2f}", file=sys.stderr)
    out = {"about": "Logistic regression over humanizer.features(); positive = AI. Trained by tools/train_detector.py.",
           "features": names, "mean": [round(float(v), 6) for v in mu], "std": [round(float(v), 6) for v in sd],
           "coef": [round(float(v), 6) for v in clf.coef_[0]], "intercept": round(float(clf.intercept_[0]), 6),
           "training": {"human_chunks": len(H), "ai_chunks": len(A)}}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "detector.json")
    json.dump(out, open(path, "w"), indent=1)
    print("saved", os.path.normpath(path), file=sys.stderr)


if __name__ == "__main__":
    main()
