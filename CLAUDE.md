# Blog Humanizer workflow

Whenever the user pastes text to humanize (a blog draft, section, intro, etc.), follow this process every time.
Do NOT rewrite the text yourself first.

1. Save the pasted text exactly as given to `input.md` in this folder.
2. Run the code:
   ```bash
   python3 humanizer.py input.md --log
   ```
   The output goes to `input.humanized.md`, and the before/after report prints at the end.
   - If the user's drafts must pass AI detectors (GPTZero, Originality.ai, ZeroGPT, Copyleaks) and an Anthropic key
     is available (`ANTHROPIC_API_KEY` set, or `ant auth status` shows an active credential), run
     `python3 humanizer.py input.md --rewrite --log` instead. It prints "CHECK THESE" for facts that went missing:
     put each one back.
   - For a harder search: `--variants 16`. For a different take: `--seed N`.
   - By default the script adds no lines of its own and keeps every line and paragraph break as given.
     `--intensity 0.5` adds a few reactions ("That's a big number."); use it only if the user asks.
   - To see which sentences sound most AI: `--explain`.
3. Read `input.humanized.md` as a whole and check:
   - grammar and wording (agreement, capitalization, a/an, fragments, comma splices)
   - meaning unchanged (facts, numbers, names, claims). The guard checks numbers, names and negations, but read anyway.
   - structure: every heading, list item and paragraph is still on its own line, in the same place
   - the AI-likeness score. If it's still high, the remaining issue is usually structure (long colon lists, the same
     sentence shape repeated). Point those sentences out to the user rather than rewriting the piece.
4. If something is wrong, make only the minimal fix to that spot. Don't restyle the rest.
   If a rule caused the mistake, also fix the rule in `humanizer.py` and add a test to `tests/test_humanizer.py`,
   then run `python3 -m unittest discover tests`.
5. Give the user the final text plus the before/after report, and list any manual fixes you made.

Style target: human B2B blog voice (Backlinko, MKT1, Zapier, Salesforce, strong Substacks): plain words,
contractions, short punchy lines mixed with longer ones, "you" address, spoken transitions (So, But, Plus),
no em dashes, no AI filler. Research and limits: `RESEARCH.md`.
