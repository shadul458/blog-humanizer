# Blog Humanizer

Rule-based humanizer for AI-written B2B blog content (no AI calls, Python 3 standard library only).
It removes AI filler and vocabulary, adds contractions and spoken transitions, varies sentence rhythm,
inserts human phrases where context fits, and scores AI-likeness before/after.

```bash
python3 humanizer.py draft.md            # writes draft.humanized.md + prints report
python3 humanizer.py draft.md --log      # also list every change
python3 humanizer.py draft.md --seed 7   # different variation
cat draft.md | python3 humanizer.py -    # stdin -> stdout
```

See `CLAUDE.md` for the paste -> run -> review workflow, and `sample_ai.md` / `sample_ai.humanized.md` for an example.
