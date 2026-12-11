# Blog Humanizer workflow

Whenever the user pastes text to humanize (a blog draft, section, intro, etc.),
follow this process every time. Do NOT rewrite the text yourself first.

1. Save the pasted text exactly as given to `input.md` in this folder.
2. Run the code:
   ```bash
   python3 humanizer.py input.md --log
   ```
   Output goes to `input.humanized.md`; the before/after AI-likeness report prints at the end.
   For a different variation, add `--seed N`. For fewer/more human touches, `--intensity 0.5` or `--intensity 1.5`.
3. Read `input.humanized.md` as a whole and check it:
   - grammar and wording (subject-verb agreement, capitalization, a/an, broken sentences)
   - meaning unchanged (no facts, numbers, names or claims altered)
   - inserted human phrases ("Sound familiar?", "Here's the catch:", "That's a big number.") fit the context
4. If something is wrong, make only the minimal fix to that spot. Do not restyle the rest.
   If a rule produced the mistake, also fix the rule in `humanizer.py` so it does not repeat.
5. Give the user the final text plus the before/after score, and list any manual fixes you made.

Style target: human B2B blog voice (Backlinko, MKT1, Zapier, Salesforce, strong Substacks):
plain words, contractions, short punchy lines mixed with longer ones, "you" address,
spoken transitions (So, But, Plus, Here's the thing), no em dashes, no AI filler.
