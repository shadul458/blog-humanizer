# Blog Humanizer

Rewrites AI-written B2B blog drafts so they read like a person wrote them. It's rule-based, makes no AI calls, and
needs only Python 3 (standard library).

It cuts AI filler and structures, swaps 3,695 data-ranked AI-overused words for plain ones (handling verb tenses),
adds contractions and spoken transitions, and varies sentence rhythm. Every sentence is checked so numbers, names,
links and negations survive. It builds several variants and keeps the one its trained detector scores most human.

**Web app:** https://shadul458.github.io/blog-humanizer/ (paste a draft, click Humanize; nothing to install).

## Strongest mode: Claude rewrite (`--rewrite`)

The rules swap words, but detectors like GPTZero, Originality.ai, ZeroGPT and Copyleaks mostly measure sentence
structure. `--rewrite` first has Claude rewrite the structure under a strict brief (`rewrite.py`): uneven sentence
and paragraph lengths, plain words, no AI patterns, no invented facts. It then revises once if a number, link or name
went missing or sentences still read as AI, runs the rules as a cleanup, and lists anything from your draft that
didn't survive. It costs a few cents per post.

```bash
pip install anthropic
ant auth login                                # or: export ANTHROPIC_API_KEY=sk-ant-...
python3 humanizer.py draft.md --rewrite
```

In the web app, tick **Rewrite with Claude first** and paste your API key (it stays in your browser).
No tool can guarantee a "human" verdict from every detector. Read the result before publishing.

## Rules only (free, offline)

```bash
python3 humanizer.py draft.md                 # writes draft.humanized.md and prints a before/after report
python3 humanizer.py draft.md --log           # also list every change
python3 humanizer.py draft.md --explain       # show the most AI-sounding sentences first
python3 humanizer.py draft.md --variants 16   # search harder for the most human version
python3 humanizer.py draft.md --score-only    # just score a text
cat draft.md | python3 humanizer.py -         # stdin -> stdout
python3 humanizer.py draft.md --rewrite --passes 3 --effort xhigh   # Claude rewrite, more revision
python3 -m unittest discover tests            # 28 tests (the rewrite tests use a stand-in, no API calls)
```

| File | What it is |
|---|---|
| `humanizer.py` | The engine and command line |
| `rewrite.py` | The Claude rewrite pass: the style brief, the fact check and the revision loop |
| `data/ai_lexicon.json` | 3,695 AI-overused words, weighted by how much more often AI uses them than people do |
| `data/detector.json` | Style-based AI-text detector (AUC 0.994 on held-out text) |
| `tools/` | Scripts that rebuild the lexicon and detector and evaluate the humanizer |
| `tests/` | Regression tests and six AI-written B2B fixtures |
| `index.html` | Web app: runs this same `humanizer.py` in the browser via Pyodide. Live at https://shadul458.github.io/blog-humanizer/ |
| `RESEARCH.md` | Sources, measurements, results and limits |
| `CLAUDE.md` | The paste → run → review workflow |

The author's layout is kept: every heading, list item and paragraph stays on its own line, and nothing is
added by default. Results: on six AI-written B2B drafts, detector AI-likeness drops from 98–100 to 14–74. Numbers and names stay intact,
and human writing passes through essentially unchanged. See `RESEARCH.md` for the method and limits.
