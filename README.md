# Blog Humanizer

Rewrites AI-written B2B blog drafts so they read like a person wrote them. It's rule-based, makes no AI calls, and
needs only Python 3 (standard library).

It cuts AI filler and structures, swaps 3,695 data-ranked AI-overused words for plain ones (handling verb tenses),
adds contractions and spoken transitions, and varies sentence rhythm. Every sentence is checked so numbers, names,
links and negations survive. It builds several variants and keeps the one its trained detector scores most human.

**Web app:** https://shadul458.github.io/blog-humanizer/ (paste a draft, click Humanize; nothing to install).

```bash
python3 humanizer.py draft.md                 # writes draft.humanized.md and prints a before/after report
python3 humanizer.py draft.md --log           # also list every change
python3 humanizer.py draft.md --explain       # show the most AI-sounding sentences first
python3 humanizer.py draft.md --variants 16   # search harder for the most human version
python3 humanizer.py draft.md --score-only    # just score a text
cat draft.md | python3 humanizer.py -         # stdin -> stdout
python3 -m unittest discover tests            # 22 regression tests
```

| File | What it is |
|---|---|
| `humanizer.py` | The engine and command line |
| `data/ai_lexicon.json` | 3,695 AI-overused words, weighted by how much more often AI uses them than people do |
| `data/detector.json` | Style-based AI-text detector (AUC 0.994 on held-out text) |
| `tools/` | Scripts that rebuild the lexicon and detector and evaluate the humanizer |
| `tests/` | Regression tests and six AI-written B2B fixtures |
| `index.html` | Web app: runs this same `humanizer.py` in the browser via Pyodide. Live at https://shadul458.github.io/blog-humanizer/ |
| `RESEARCH.md` | Sources, measurements, results and limits |
| `CLAUDE.md` | The paste → run → review workflow |

Results: on six AI-written B2B drafts, detector AI-likeness drops from 98–100 to 21–81. Numbers and names stay intact,
and human writing passes through essentially unchanged. See `RESEARCH.md` for the method and limits.
