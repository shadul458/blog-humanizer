"""Regression tests. Run: python3 -m unittest discover tests -v"""
import glob
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import humanizer as H  # noqa: E402


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def hz(text, **kw):
    return H.humanize(text, variants=kw.pop("variants", 3), seed=kw.pop("seed", 1), **kw)[0]


class Accuracy(unittest.TestCase):
    """Meaning must survive: numbers, names, links, code, negations."""

    def test_numbers_kept(self):
        t = "Revenue grew 37.5% to $4.2M in Q3 2025, and 1,200 customers renewed. Churn fell from 8% to 5%."
        self.assertEqual(sorted(re.findall(r"\d[\d,.]*", t)), sorted(re.findall(r"\d[\d,.]*", hz(t))))

    def test_names_kept(self):
        t = "Tools like HubSpot and Klaviyo enable teams to leverage data. Moreover, Salesforce Data Cloud fosters trust."
        out = hz(t)
        for name in ("HubSpot", "Klaviyo", "Salesforce", "Data", "Cloud"):
            self.assertIn(name, out)

    def test_links_and_code_untouched(self):
        t = ("Furthermore, you can leverage [our robust guide](https://example.com/robust-guide) or run `utilize --fast`.\n\n"
             "```python\nx = 'It is important to note that'  # robust\n```\n\nEmail team@example.com today.")
        out = hz(t)
        self.assertIn("[our robust guide](https://example.com/robust-guide)", out)
        self.assertIn("`utilize --fast`", out)
        self.assertIn("x = 'It is important to note that'  # robust", out)
        self.assertIn("team@example.com", out)

    def test_negation_kept(self):
        out = hz("AI does not replace sales leaders. It is not a silver bullet. Teams cannot skip the basics.")
        self.assertEqual(len(re.findall(r"n't|not|cannot", out)), 3)

    def test_not_only_but_also(self):
        out = hz("This model not only reduces costs but also speeds up onboarding.")
        self.assertIn("reduces costs and speeds up onboarding", out)


class Grammar(unittest.TestCase):
    """Every slip found in review becomes a test."""

    def test_agreement_let(self):
        self.assertIn("these tools let teams spot", hz("Moreover, these tools enable teams to spot risk early."))
        self.assertIn("lets teams spot", hz("The platform enables teams to spot risk early."))

    def test_equip_with(self):
        self.assertIn("gives reps the content", hz("Sales enablement equips reps with the content they need."))

    def test_participle(self):
        out = hz("The data has demonstrated a clear trend, and it demonstrated the gap.")
        self.assertIn("has shown", out)
        self.assertIn("it showed", out)

    def test_help_to(self):
        self.assertIn("helps them make", hz("It empowers them to make smarter decisions."))

    def test_lowercase_after_comma(self):
        out = hz("To address these challenges, it is crucial to design a better journey.")
        self.assertIn(", you need to design", out)

    def test_dash_appositive_not_fragment(self):
        out = hz('Start by identifying the "aha moment" — the point at which users first realize the value of your product.')
        self.assertNotRegex(out, r'moment"?\. The point')

    def test_dash_pronoun_clause(self):
        out = hz("Clean data is not just an operational concern — it is a strategic asset that drives growth.")
        self.assertNotIn(", it's a strategic", out)
        self.assertNotIn("—", out)

    def test_heading_title_case(self):
        self.assertEqual(hz("# Product-Led Growth: A Game-Changer for B2B SaaS").strip(), "# Product-Led Growth: A Big Deal for B2B SaaS")

    def test_game_changing_adjective(self):
        self.assertNotIn("a huge for", hz("It was a game-changer for us.").lower())

    def test_stat_reaction_fits(self):
        out = hz("Studies show that 63% of customers consider onboarding when they subscribe. Companies with a plan keep more users.")
        self.assertNotIn("gap", out)

    def test_no_broken_output_on_fixtures(self):
        for path in glob.glob(os.path.join(os.path.dirname(__file__), "fixtures", "*.md")):
            out = hz(read(path))
            prose = "\n".join(l for l in out.splitlines() if l and not l.startswith(("#", "-", "```")))
            with self.subTest(fixture=os.path.basename(path)):
                self.assertNotRegex(prose, r"\b(\w+) \1\b")               # doubled word
                self.assertNotRegex(prose, r" [,.;:!?]")                  # space before punctuation
                self.assertNotRegex(prose, r"[.!?] [a-z]")                # lowercase sentence start
                self.assertNotRegex(prose, r"[,;:] [A-Z][a-z]+ (?:need|can|will)\b")  # stray capital
                self.assertNotIn("—", prose)


class Restraint(unittest.TestCase):
    """Leave human writing, nouns and UI instructions alone."""

    def test_ui_navigate(self):
        self.assertIn("navigate to the settings page", hz("First, navigate to the settings page."))

    def test_leverage_noun(self):
        self.assertIn("leverage in negotiations", hz("Big customers have leverage in negotiations."))

    def test_let_us_know(self):
        self.assertIn("let us know", hz("Please let us know what you think."))

    def test_contraction_not_at_end(self):
        self.assertIn("what it is.", hz("The answer is what it is."))

    def test_human_text_mostly_unchanged(self):
        t = ("I wrote the first version in a weekend. It was ugly, but people used it. "
             "That surprised me, so I kept going. Most of what I know about startups I learned that year.")
        out = hz(t)
        changed = sum(a != b for a, b in zip(t.split(), out.split())) + abs(len(t.split()) - len(out.split()))
        self.assertLessEqual(changed, 3)

    def test_detector_separates(self):
        if not H.DETECTOR:
            self.skipTest("no detector")
        ai = read(os.path.join(os.path.dirname(__file__), "fixtures", "b2b_sales.md"))
        human = ("I wrote the first version in a weekend. It was ugly, but people used it, and that surprised me. "
                 "So I kept going. Looking back, most of what I know about startups I learned that year, mostly by "
                 "getting things wrong. We'd ship something on Monday and by Wednesday we knew if it worked.")
        self.assertGreater(H.detector_prob(ai), 0.8)
        self.assertLess(H.detector_prob(human), 0.5)


class Structure(unittest.TestCase):
    """The author's layout survives: headings, list items and paragraphs keep their own lines."""
    DRAFT = read(os.path.join(os.path.dirname(__file__), "fixtures", "b2b_lines.md"))

    def lines(self, text):
        return [l.strip() for l in text.splitlines() if l.strip()]

    def test_every_line_stays_a_line(self):
        self.assertEqual(len(self.lines(hz(self.DRAFT))), len(self.lines(self.DRAFT)))

    def test_plain_heading_keeps_its_own_line(self):
        out = self.lines(hz(self.DRAFT))
        self.assertIn("What sales teams actually use it for", out)
        self.assertIn("Setting it up in Claude", out)

    def test_list_item_label_stays_with_its_text(self):
        out = self.lines(hz(self.DRAFT))
        self.assertTrue(any(l.startswith("Call prep. A brief before each meeting") for l in out))
        self.assertTrue(any(l.startswith("Follow-ups and CRM notes. Drafts") for l in out))
        self.assertTrue(any(l.startswith("2. Upload your sales playbook") for l in out))

    def test_blank_line_paragraphs_not_resplit(self):
        para = ("Sales teams waste hours on admin. Reps log calls by hand. Managers chase updates. "
                "Forecasts slip. Deals stall without anyone noticing. Nobody trusts the numbers.")
        self.assertEqual(len([p for p in hz(para).split("\n\n") if p.strip()]), 1)

    def test_hard_wrapped_lines_are_rejoined(self):
        out = hz("Reps spend a lot of time\nsearching for content they need.\n")
        self.assertEqual(len(self.lines(out)), 1)

    def test_comma_so_is_not_chopped_into_a_fragment(self):
        s = ("Connect your CRM and upload the playbook that explains how you sell to mid-market buyers in North "
             "America and Europe, so its answers come from your deals and your own process instead of generic advice.")
        self.assertIn(", so its answers come from your deals", hz(s))

    def test_no_stock_lines_by_default(self):
        out = hz(self.DRAFT)
        for line in H.STAT_REACTIONS + H.STRUGGLE_REACTIONS + ["Think about that for a second.", "Here's the catch"]:
            self.assertNotIn(line, out)


if __name__ == "__main__":
    unittest.main()
