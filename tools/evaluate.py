#!/usr/bin/env python3
"""
Evaluate the humanizer on real AI text: detector P(AI) before/after, how often the
guard steps in, and whether numbers and names survive. Optionally runs on human text
to check the rewrite does no harm there.

Usage: python tools/evaluate.py --ai /path/slop-forensics/results_by_domain [--human /path/corpora] [-n 60]
"""
import argparse, glob, json, os, random, re, statistics, sys, time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import humanizer as H  # noqa: E402
from train_detector import chunks, clean_md, human_texts  # noqa: E402


def sample_ai(root, n, rng):
    files = sorted(glob.glob(os.path.join(root, "varied_prompts", "datasets", "*.jsonl")))
    pool = []
    for p in files:
        lines = open(p, encoding="utf-8").readlines()[-300:]  # tail: least used in training
        for line in lines:
            o = json.loads(line).get("output") or ""
            for c in chunks(clean_md(o)):
                pool.append(c)
                break
    rng.shuffle(pool)
    return pool[:n]


def run(texts, label):
    before, after, reverts, kept_nums, kept_names, secs = [], [], 0, 0, 0, 0.0
    for t in texts:
        t0 = time.time()
        out, h, _ = H.humanize(t, variants=6)
        secs += time.time() - t0
        before.append(H.detector_prob(t))
        after.append(H.detector_prob(out))
        reverts += h.reverts
        kept_nums += sorted(re.findall(r"\d[\d,.]*\d|\d", t)) == sorted(re.findall(r"\d[\d,.]*\d|\d", out))
        names = set(re.findall(r"(?<=[a-z,] )[A-Z][a-z]+", t))
        kept_names += all(n in out for n in names)
    n = len(texts)
    print(f"\n[{label}] {n} passages, {secs / n:.2f}s each")
    print(f"  mean P(AI) before {statistics.mean(before):.2f} -> after {statistics.mean(after):.2f}")
    print(f"  called AI (P>0.5) before {sum(b > .5 for b in before)}/{n} -> after {sum(a > .5 for a in after)}/{n}")
    print(f"  numbers intact {kept_nums}/{n}, names intact {kept_names}/{n}, guard fallbacks {reverts}")
    return texts


ap = argparse.ArgumentParser()
ap.add_argument("--ai", required=True)
ap.add_argument("--human")
ap.add_argument("-n", type=int, default=60)
a = ap.parse_args()
rng = random.Random(7)
ai = run(sample_ai(a.ai, a.n, rng), "AI text")
if a.human:
    pg = [c for t in human_texts(a.human)["paul_graham"][-40:] for c in list(chunks(t))[:1]][: a.n // 2]
    run(pg, "human text (Paul Graham)")
print("\nexample (AI passage, first 600 chars):\n--- before ---\n" + ai[0][:600] + "\n--- after ---\n" + H.humanize(ai[0], variants=6)[0][:700])
