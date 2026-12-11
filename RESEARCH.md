# What the humanizer is built on

## Sources

| Source | What we took from it |
|---|---|
| Kobak et al. 2024, [Delving into LLM-assisted writing in biomedical publications through excess vocabulary](https://arxiv.org/abs/2406.07016) (15M PubMed abstracts) | The method: find words whose use jumped above the human baseline ("delves", "showcasing", "underscores", "crucial"). |
| Paech et al. 2026 (ICLR), [Antislop](https://arxiv.org/abs/2510.15061), and the [slop-forensics](https://github.com/sam-paech/slop-forensics) corpus | 26.6M tokens of essays and answers from 10 models. We measured each word's frequency against the [wordfreq](https://pypi.org/project/wordfreq/) English baseline and kept words that at least 7 of 10 models overuse: `data/ai_lexicon.json`, 3,695 words. |
| Wikipedia, "Signs of AI writing" (WikiProject AI Cleanup; [TechCrunch summary](https://techcrunch.com/2025/11/20/the-best-guide-to-spotting-ai-writing-comes-from-wikipedia/)) | Structures: "serves as", "a testament to", "plays a pivotal role", "underscores the importance", trailing "-ing" analysis clauses, em dashes. |
| [stop-slop](https://github.com/hardikpandya/stop-slop) | Throat-clearing openers, "not X but Y" contrasts, intensifier adverbs, vague declaratives. It also flags phrases v1 *added* ("Here's the thing", "Let that sink in") as newer-model tells, so v2 dropped them and caps fragment questions ("Bottom line?") at one per piece. |
| [GPTZero on perplexity and burstiness](https://gptzero.me/news/perplexity-and-burstiness-what-is-it/) | Modern detectors are trained classifiers, not just perplexity. So v2 trains one and picks the variant it scores most human. |

## Most overused words (AI vs human English frequency, slop-forensics corpus)

multifaceted ×335 · underscores ×244 · underscoring ×187 · fostering ×178 · interconnectedness ×163 · foundational ×129 ·
fosters ×114 · leveraging ×100 · exemplifies ×95 · posits ×94 · necessitates ×93 · delves ×88 · advancements ×85 ·
interplay ×83 · complexities ×82 · delve ×78 · emphasizing ×73 · transformative ×68 · meticulously ×68 · navigating ×63 ·
holistic ×60 · pivotal ×58 · ensures ×56 · cornerstone ×55 · tapestry ×32 · crucial ×30 · seamless ×35

## Detector (`data/detector.json`)

Logistic regression over 57 style features (AI-vocabulary density, punctuation, contractions, sentence rhythm,
function words, openers). It uses no topic words.

- Human training text: Paul Graham essays, PostHog blog posts from 2019–2022 (B2B SaaS, before ChatGPT), Basecamp
  handbook, and the Brown, Reuters, ABC science and webtext corpora. 10,402 chunks of 150–350 words.
- AI training text: 3,300 chunks from 10 models.
- Held-out AUC 0.994, accuracy 96.5%.
- Accuracy on a whole human source left out of training: Paul Graham 99%, Reuters 98%, ABC 97%, webtext 94%,
  Brown 85%, PostHog 76%, Basecamp 46%.

The PostHog and Basecamp numbers show why B2B text had to be in the training data: without it, the detector called
real human B2B writing "AI" because of its vocabulary.

## Results (`tools/evaluate.py`, `tests/fixtures`)

| Test | Before | After |
|---|---|---|
| 6 AI-written B2B blog drafts: detector AI-likeness | 98–100 | 14–74 |
| 60 general AI passages (corpus): mean P(AI) | 0.86 | 0.76 |
| 30 human essays (Paul Graham): mean P(AI) | 0.08 | 0.07 (left alone) |
| Numbers and names intact | | 90/90 passages |
| Speed | | ~0.6 s for 1,800 words × 8 variants |

## Limits

- Rules can swap words and fix known structures. They can't rewrite sentence structure the way a person does. On
  general AI text, the remaining signal is mostly structural: colons, comma density, "a/the/and" rates, word length.
- The detector is a proxy built for this tool. It is not GPTZero, Originality.ai or Turnitin, and a low score is
  not a guarantee against them.
- The final review (grammar, meaning, fit) is still a human or Claude step: see `CLAUDE.md`.

## Rebuilding the data

```bash
pip install wordfreq scikit-learn numpy
git clone --depth 1 https://github.com/sam-paech/slop-forensics
python tools/build_lexicon.py slop-forensics/results_by_domain
python tools/train_detector.py --ai slop-forensics/results_by_domain --human /path/to/corpora
python tools/evaluate.py --ai slop-forensics/results_by_domain --human /path/to/corpora
```

`/path/to/corpora` holds `pg/` ([DevFloor/PG](https://github.com/DevFloor/PG)), `posthog/`
([PostHog/posthog.com](https://github.com/PostHog/posthog.com), `contents/`), `basecamp/`
([basecamp/handbook](https://github.com/basecamp/handbook)) and the NLTK `brown`, `reuters`, `abc`, `webtext`
corpora unzipped from [nltk_data](https://github.com/nltk/nltk_data/tree/gh-pages/packages/corpora).
