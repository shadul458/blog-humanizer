#!/usr/bin/env python3
"""
Build data/ai_lexicon.json: words that AI models overuse compared with human English.

Method (after Kobak et al. 2024 "excess vocabulary" and Paech et al. 2026 "Antislop"):
  - AI corpus: slop-forensics generated essays + varied-prompt answers from 10 models
    (https://github.com/sam-paech/slop-forensics, results_by_domain/*/datasets/*.jsonl)
  - Human baseline: wordfreq (Speer et al.), general English frequency across
    Wikipedia, books, news, web, subtitles, Reddit, Twitter
  - ratio = AI frequency / human frequency, per model
  - keep words overused by >= 7 of 10 models (removes topic words) that are mostly
    lowercase in AI text (removes names) and frequent enough to matter

Usage: python tools/build_lexicon.py /path/to/slop-forensics/results_by_domain
Needs: pip install wordfreq
"""
import collections, glob, json, math, os, re, sys
from wordfreq import word_frequency

root = sys.argv[1]
per_model = collections.defaultdict(collections.Counter)
caps = collections.Counter()
totals = collections.Counter()
TOK = re.compile(r"[A-Za-z][a-z'-]*[a-z]|[A-Za-z]")
for path in glob.glob(os.path.join(root, "*", "datasets", "*.jsonl")):
    model = os.path.basename(path).replace("generated_", "").replace(".jsonl", "")
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f):
            if i >= 1500:
                break
            try:
                text = json.loads(line).get("output") or ""
            except ValueError:
                continue
            for t in TOK.findall(text):
                low = t.lower()
                per_model[model][low] += 1
                totals[model] += 1
                if t[0].isupper():
                    caps[low] += 1

models = sorted(per_model)
print(f"{len(models)} models, {sum(totals.values()):,} tokens", file=sys.stderr)
allc = collections.Counter()
for m in models:
    allc.update(per_model[m])
N = sum(totals.values())

rows = []
for w, c in allc.items():
    if c < 60 or len(w) < 4 or "'" in w:
        continue
    if caps[w] / c > 0.5:            # mostly capitalized -> name / heading word
        continue
    hf = word_frequency(w, "en")
    if hf <= 0:
        continue
    af = c / N
    ratios = [(per_model[m][w] / totals[m]) / hf for m in models]
    overused_by = sum(r >= 3 for r in ratios)
    if overused_by < 7:
        continue
    ratio = af / hf
    if ratio < 4:
        continue
    rows.append({"word": w, "ratio": round(ratio, 1), "models": overused_by,
                 "ai_per_million": round(af * 1e6, 1), "human_per_million": round(hf * 1e6, 2),
                 "weight": round(min(3.0, math.log10(ratio)), 2)})

rows.sort(key=lambda r: -r["ratio"] * math.log(1 + r["ai_per_million"]))

# Normal B2B vocabulary: AI overuses it too, but it is legitimate. Counted at 1/4 weight, never replaced.
B2B = set("""onboarding workflows workflow dashboards dashboard metrics stakeholders stakeholder scalability scalable
touchpoints personalization personalized analytics integrations integration roadmap workforce upskilling reskilling
omnichannel actionable insights strategies strategic initiatives outcomes engagement sustainability sustainable
transparency accountability profitability operational organizational frameworks framework ecosystem platforms optimize
optimizing iterative proactive proactively prioritize prioritizing prioritized prioritizes prioritization mentorship
differentiator bottlenecks pitfalls innovation innovate collaborative governance compliance regulatory adoption
automation customer-centricity discoverability searchability accessibility streamline refine adapt evolve dynamics
diversification interventions implications considerations preferences practices risks mechanisms environments
partnerships strengths technological algorithmic digitalization cybersecurity telehealth policymakers learners empathy
cultural understanding challenges integrating integrates embedding sourcing structured measurable immersive commitment""".split())
NOISE = set("essay conclusion frac espec wget ejemplo datos pode raro tica conto labas laba juego abaft fianc acnes censer "
            "espa didn doesn hadn hasn haven isn wasn weren couldn shouldn wouldn aren mustn needn".split())
words = {}
for r in rows:
    if r["human_per_million"] < 0.1 or r["word"] in NOISE:   # rare, foreign or topic words
        continue
    words[r["word"]] = r["weight"] if r["word"] not in B2B else round(r["weight"] * 0.25, 2)
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "ai_lexicon.json")
json.dump({"about": "AI-overused words. weight = log10(AI/human frequency ratio), capped at 3; common B2B terms "
                    "down-weighted. Built by tools/build_lexicon.py from the slop-forensics corpus (10 models) vs the "
                    "wordfreq English baseline.", "words": words}, open(out, "w"), separators=(",", ":"))
print(f"{len(rows)} candidates, {len(words)} kept -> {os.path.normpath(out)}", file=sys.stderr)
for r in rows[:60]:
    print(f'{r["word"]:22} x{r["ratio"]:<7} {r["models"]}/10  ai={r["ai_per_million"]}/M')
