#!/usr/bin/env python3
"""
Blog Humanizer: turns AI-sounding blog drafts into human-sounding B2B prose.

Rule-based, no AI calls, standard library only. The rules copy habits of
human B2B bloggers (Backlinko, MKT1, Zapier, Salesforce, good Substacks):

  1. Cut AI filler ("It's important to note that", "In today's fast-paced world")
  2. Swap AI vocabulary for plain words (leverage -> use, robust -> solid)
  3. Swap stiff transitions for spoken ones (Furthermore -> Plus, Therefore -> So)
  4. Use contractions (do not -> don't, it is -> it's)
  5. Drop em dashes and semicolons (strong AI tells)
  6. Vary rhythm: split long sentences, add short punchy lines, shorter paragraphs
  7. Add human phrases where the context fits ("Here's the catch:",
     "Sound familiar?", "Why does X matter? Because ...", "The result?")
  8. Score the text before and after (AI-likeness 0-100)

Usage:
  python3 humanizer.py input.md                 # writes input.humanized.md
  python3 humanizer.py input.md -o out.md
  cat draft.txt | python3 humanizer.py -        # stdin -> stdout
  python3 humanizer.py input.md --seed 7        # a different variation
  python3 humanizer.py input.md --score-only    # just the AI-likeness report
"""

import argparse
import hashlib
import random
import re
import statistics
import sys

# ---------------------------------------------------------------------------
# 1. Filler phrases to delete outright (the next word gets capitalized)
# ---------------------------------------------------------------------------
DELETE_PATTERNS = [
    r"In today['’]s (?:[\w-]+ ){0,4}(?:world|landscape|age|era|environment|economy|market|climate),\s*",
    r"In an? (?:[\w-]+ ){0,3}(?:world|landscape|age|era) (?:where|of) [^,]{0,60},\s*",
    r"It(?: is|['’]s) (?:important|worth|crucial|essential|key|vital) to (?:note|remember|mention|highlight|recognize|understand|point out) that\s+",
    r"It(?: is|['’]s) (?:important|worth|crucial|essential) to (?:note|remember|mention|highlight)(?:,)?\s+",
    r"It goes without saying that\s+",
    r"Needless to say,\s*",
    r"It should be noted that\s+",
    r"Notably,\s*",
    r"Interestingly,\s*",
    r"Indeed,\s*",
    r"Essentially,\s*",
    r"(?:Simply put|Put simply),\s*(?=\w)",
    r"As (?:we|you) can see,\s*",
    r"As mentioned (?:earlier|above|before),\s*",
]

# ---------------------------------------------------------------------------
# 2. Word / phrase swaps. Value: string or list of options (picked per seed).
#    Case of the first letter is preserved.
# ---------------------------------------------------------------------------
PHRASE_SWAPS = [
    # openers / framing
    (r"In the (?:ever[- ]evolving|rapidly evolving|ever[- ]changing|fast[- ]paced|dynamic|modern) (?:world|landscape|realm|space) of", "In"),
    (r"In this (?:article|blog post|blog|post|guide), we will (?:explore|discuss|delve into|examine|look at|dive into|cover)", "In this post, we'll walk through"),
    (r"In this (?:article|blog post|blog|post|guide), (?:we|I) (?:explore|discuss|examine)", "In this post, we'll walk through"),
    (r"This (?:article|blog post|guide) will (?:explore|discuss|examine|delve into)", "This post walks through"),
    (r"Let(?: us|['’]s) (?:delve|dive) (?:deeper )?into", "Let's dig into"),
    (r"Let(?: us|['’]s) take a (?:closer )?look at", "Let's look at"),
    (r"Let us explore", "Let's look at"),
    # fancy verbs
    (r"delve(?:s)? (?:deeper )?into", "dig into"),
    (r"delving into", "digging into"),
    (r"leverag(?:e|ing)(?= (?:the|your|our|their|this|these|those|its|it|them|AI|data|existing|a|an|tools|technology|automation)\b)", None),  # handled by callable below
    (r"utiliz(?:e|es|ed|ing)|utilis(?:e|es|ed|ing)", None),
    (r"utilization|utilisation", "use"),
    (r"harness(?:es|ed|ing)?(?= (?:the|your|its|this|these|AI|data)\b)", None),
    (r"enhanc(?:e|es|ed|ing)", None),
    (r"foster(?:s|ed|ing)?", None),
    (r"facilitat(?:e|es|ed|ing)", None),
    (r"empower(?:s|ing)?(?= \w+ to\b)", None),
    (r"ensur(?:e|es|ed|ing)(?: that)?", None),
    (r"commenc(?:e|es|ed|ing)", None),
    (r"assist(?:s|ed|ing)?(?= (?:you|with|in|them|teams|users|customers)\b)", None),
    (r"demonstrat(?:e|es|ing)\b", None),
    (r"showcas(?:e|es|ing)\b", None),
    (r"embark(?:s|ed|ing)? on", None),
    (r"elevat(?:e|es|ing)(?= (?:your|the|their|our|its)\b)", None),
    (r"revolutioniz(?:e|es|ing)", None),
    (r"unlock(?:s|ing)? the (?:full |true )?(?:potential|power|value) of", "get the most out of"),
    (r"navigat(?:e|ing) the complexities of", "deal with"),
    (r"(?:plays?|playing) an? (?:crucial|vital|key|pivotal|significant|important|critical|central) role in", "is a big part of"),
    (r"(?:allows|enables) (you|users|teams|companies|businesses|marketers|us|them|people|customers|reps|sellers) to\b", r"lets \1"),
    (r"(?:allow|enable) (you|users|teams|companies|businesses|marketers|us|them|people|customers|reps|sellers) to\b", r"let \1"),
    (r"boasts", "has"),
    # fancy adjectives / nouns
    (r"robust", ["solid", "strong"]),
    (r"seamlessly", "smoothly"),
    (r"seamless", ["smooth", "easy"]),
    (r"cutting[- ]edge", ["modern", "new"]),
    (r"state[- ]of[- ]the[- ]art", "modern"),
    (r"game[- ]chang(?:er|ing)", ["big deal", "huge"]),
    (r"comprehensive", ["complete", "full"]),
    (r"meticulous(?=\b)", "careful"),
    (r"meticulously", "carefully"),
    (r"pivotal", "key"),
    (r"paramount", "critical"),
    (r"multifaceted", "complex"),
    (r"intricate", "complex"),
    (r"ever[- ]evolving", "always-changing"),
    (r"holistic", "big-picture"),
    (r"synergy", "teamwork"),
    (r"synergies", "wins"),
    (r"tapestry", "mix"),
    (r"realm", "world"),
    (r"(digital|marketing|business|SaaS|B2B|tech|technology|sales|AI) landscape", r"\1 world"),
    (r"a testament to", "proof of"),
    (r"endeavou?rs?", "efforts"),
    (r"optimal", "best"),
    (r"invaluable", "really useful"),
    (r"(?:a )?myriad (?:of )?", "tons of "),
    (r"a plethora of", "a ton of"),
    (r"a (?:wide|diverse|broad) (?:range|variety|array) of", ["all kinds of", "lots of"]),
    (r"an array of", "a bunch of"),
    (r"numerous", "many"),
    (r"the majority of", "most"),
    (r"individuals", "people"),
    (r"approximately", ["about", "roughly"]),
    (r"additional", ["extra", "more"]),
    (r"subsequently", "then"),
    (r"in order to", "to"),
    (r"prior to", "before"),
    (r"due to the fact that", "because"),
    (r"in the event that", "if"),
    (r"at this point in time", "right now"),
    (r"with (?:regard|respect) to|in regards? to", "about"),
    (r"in today['’]s (?:digital )?(?:age|era)", "today"),
    (r"very unique", "unique"),
    (r"(?:several|numerous|multiple|various) (ways|reasons|benefits|strategies|tips|steps|factors|options)", r"a few \1"),
    (r"one of the most (important|crucial|critical|essential|significant)", "one of the biggest"),
    (r"is (?:essential|crucial|vital|paramount) for", "matters for"),
    (r"It(?: is|['’]s) (?:crucial|essential|vital|imperative) (?:for (?:you|businesses|teams|companies|marketers) )?to", "You need to"),
    (r"one should", "you should"),
    (r"one can", "you can"),
    (r"it is recommended (?:that you|to)", "you'll want to"),
]

# Callables for verbs where form matters
VERB_MAP = {
    "leverage": "use", "leveraging": "using",
    "utilize": "use", "utilizes": "uses", "utilized": "used", "utilizing": "using",
    "utilise": "use", "utilises": "uses", "utilised": "used", "utilising": "using",
    "harness": "use", "harnesses": "uses", "harnessed": "used", "harnessing": "using",
    "enhance": "improve", "enhances": "improves", "enhanced": "improved", "enhancing": "improving",
    "foster": "build", "fosters": "builds", "fostered": "built", "fostering": "building",
    "facilitate": "support", "facilitates": "supports", "facilitated": "supported", "facilitating": "supporting",
    "empower": "help", "empowers": "helps", "empowering": "helping",
    "ensure": "make sure", "ensures": "makes sure", "ensured": "made sure", "ensuring": "making sure",
    "commence": "start", "commences": "starts", "commenced": "started", "commencing": "starting",
    "assist": "help", "assists": "helps", "assisted": "helped", "assisting": "helping",
    "demonstrate": "show", "demonstrates": "shows", "demonstrating": "showing",
    "showcase": "show", "showcases": "shows", "showcasing": "showing",
    "embark on": "start", "embarks on": "starts", "embarked on": "started", "embarking on": "starting",
    "elevate": "level up", "elevates": "levels up", "elevating": "leveling up",
    "revolutionize": "change", "revolutionizes": "changes", "revolutionizing": "changing",
}

# ---------------------------------------------------------------------------
# 3. Sentence-start transitions: stiff -> spoken
#    (regex, options, keep_comma)
# ---------------------------------------------------------------------------
TRANSITIONS = [
    (r"(?:Furthermore|Moreover|Additionally|In addition|What is more),\s*", ["Plus, ", "On top of that, ", "And ", "Also, "]),
    (r"(?:Consequently|Therefore|Thus|Hence|Accordingly),\s*", ["So ", "So, "]),
    (r"(?:Nevertheless|Nonetheless|Notwithstanding),\s*", ["Still, ", "Even so, "]),
    (r"However,\s*", ["But ", "But ", "That said, "]),
    (r"(?:Ultimately|In the final analysis),\s*", ["In the end, ", "At the end of the day, "]),
    (r"(?:In conclusion|To conclude|In summary|To summarize|To sum up|In essence),\s*", ["Bottom line? ", "The takeaway? ", "So, "]),
    (r"Overall,\s*", ["All in all, ", "Overall, "]),
    (r"Importantly,\s*", ["Here's the key part: "]),
    (r"(?:The truth|The reality|The fact of the matter) is(?: that)?,?\s*", ["Here's the thing: ", "Truth is, "]),
    (r"In reality,\s*", ["In practice, ", "In real life, "]),
    (r"This means(?: that)?\s+", ["In other words, ", "That means "]),
    (r"This is because\s+", ["That's because ", "Why? Because "]),
    (r"This is why\s+", ["That's why "]),
    (r"As a result,\s*", ["The result? ", "So ", "As a result, "]),
    (r"For (?:example|instance),\s*", ["For example, ", "Here's an example: ", "Take this: "]),
    (r"The key is to\s+", ["The trick is to "]),
    (r"The key takeaway (?:here )?is(?: that)?\s+", ["The big takeaway? "]),
    (r"First and foremost,\s*", ["First, "]),
    (r"Last but not least,\s*", ["Finally, "]),
    (r"Similarly,\s*", ["Same goes here: ", "Similarly, "]),
]

# Human interjections inserted only where context fits (see inject_human())
STAT_REACTIONS = ["Let that sink in.", "That's a big number.", "Think about that for a second."]
STRUGGLE_REACTIONS = ["Sound familiar?", "Sound familiar?"]

# Words that can safely be lowercased after a colon or when moved mid-sentence
COMMON_STARTS = set("""
a an the this that these those it its they them their there here we our you your
i me my he she his her what when where why how which who most many some all any
each every no not one two three few more less much most other another such so
but and or if then once while because since although though as at by for from in
into of on onto to with without about after before during over under up down out
companies businesses teams marketers sales customers users people buyers leaders
brands founders reps sellers managers agencies organizations data content email
""".split())

SUBJECT_WORDS = set("""
it this that they we you i he she these those there the most many some our your
their its each every no people teams companies customers buyers users
""".split())

ABBREVIATIONS = ["e.g.", "i.e.", "etc.", "vs.", "Mr.", "Mrs.", "Ms.", "Dr.", "Inc.", "Ltd.", "Co.", "U.S.", "St.", "No.", "approx."]


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def match_case(src, repl):
    if not repl:
        return repl
    if len(src) > 1 and src.isupper():
        return repl.upper()
    if src[0].isupper():
        return repl[0].upper() + repl[1:]
    return repl


def cap_first(s):
    m = re.search(r"[A-Za-z]", s)
    if not m:
        return s
    i = m.start()
    return s[:i] + s[i].upper() + s[i + 1:]


def lower_first_word(s, full_text):
    """Lowercase the first word if it is clearly not a proper noun."""
    m = re.match(r"(\W*)([A-Za-z][\w'’-]*)(.*)", s, re.S)
    if not m:
        return s
    pre, word, rest = m.groups()
    if word == "I" or word.startswith("I'") or word.startswith("I’"):
        return s
    if sum(1 for c in word if c.isupper()) > 1:  # SaaS, CRM, HubSpot
        return s
    low = word.lower()
    if low in COMMON_STARTS:
        return pre + low + rest
    # proper noun if it shows up capitalized in the middle of a sentence
    body = re.sub(r"^\s*#.*$", "", full_text, flags=re.M)
    if re.search(r"[a-z,;:][ \t]+" + re.escape(word) + r"\b", body):
        return s
    return pre + low + rest


class Humanizer:
    def __init__(self, text, seed=None, intensity=1.0):
        self.text = text
        self.apos = "’" if text.count("’") > text.count("'") else "'"
        if seed is None:
            seed = int(hashlib.md5(text.encode()).hexdigest()[:8], 16)
        self.rng = random.Random(seed)
        self.intensity = intensity
        words = len(re.findall(r"\w+", text))
        self.inject_budget = max(1, int(words / 110 * intensity))
        self.used = set()
        self.picked = set()
        self.log = []

    def pick(self, options):
        if isinstance(options, str):
            return options
        fresh = [o for o in options if o not in self.picked] or list(options)
        choice = self.rng.choice(fresh)
        self.picked.add(choice)
        return choice

    def a(self, s):
        return s.replace("'", self.apos)

    # ---- word level ---------------------------------------------------
    def delete_filler(self, s):
        for pat in DELETE_PATTERNS:
            def repl(m):
                self.log.append(f"cut: {m.group(0).strip()}")
                return ""
            s = re.sub(r"(?<![\w-])" + pat, repl, s, flags=re.I)
        return s

    def swap_phrases(self, s):
        for pat, rep in PHRASE_SWAPS:
            rx = re.compile(r"\b" + pat + (r"\b" if not pat.endswith((")", " ")) else ""), re.I)

            def repl(m, rep=rep):
                src = m.group(0)
                if rep is None:
                    key = src.lower()
                    key = re.sub(r" that$", "", key)
                    new = VERB_MAP.get(key)
                    if new is None:
                        return src
                elif isinstance(rep, str) and "\\" in rep:
                    new = m.expand(rep)
                else:
                    new = self.pick(rep)
                self.log.append(f"swap: {src} -> {new}")
                return match_case(src, new)
            s = rx.sub(repl, s)
        return s

    def contractions(self, s):
        A = self.apos
        nb = r"(?!\s*[.,;:!?)\"”—-])"  # don't contract right before punctuation

        def p():
            return self.rng.random() < 0.9

        def neg(m):
            w = m.group(1)
            if not p():
                return m.group(0)
            low = w.lower()
            if low == "will":
                out = "won" + A + "t"
            elif low in ("can", "cannot"):
                out = "can" + A + "t"
            else:
                out = w + "n" + A + "t"
            return match_case(w, out) if low in ("will", "can", "cannot") else out

        s = re.sub(r"\b(cannot)\b" + nb, neg, s, flags=re.I)
        s = re.sub(r"\b(do|does|did|is|are|was|were|could|should|would|has|have|had|will|can) not\b" + nb, neg, s, flags=re.I)
        s = re.sub(r"\b(it|that|there|here|what|who|he|she|everyone|nobody) is\b(?! not\b)" + nb,
                   lambda m: m.group(1) + A + "s" if p() else m.group(0), s, flags=re.I)
        s = re.sub(r"\b(you|we|they) are\b" + nb, lambda m: m.group(1) + A + "re" if p() else m.group(0), s, flags=re.I)
        s = re.sub(r"\bI am\b" + nb, "I" + A + "m", s)
        s = re.sub(r"\b(you|we|they|I) will\b" + nb, lambda m: m.group(1) + A + "ll" if p() else m.group(0), s, flags=re.I)
        s = re.sub(r"\b(it|that) will\b" + nb, lambda m: m.group(1) + A + "ll" if self.rng.random() < 0.5 else m.group(0), s, flags=re.I)
        s = re.sub(r"\b(I|you|we|they) have (been|got|seen|done|learned|built|made|found|covered|heard|tried|probably|already|never)\b",
                   lambda m: m.group(1) + A + "ve " + m.group(2), s, flags=re.I)
        s = re.sub(r"\bLet us (look|dive|explore|take|start|talk|break|get|walk|dig|begin)\b", "Let" + A + "s \\1", s)
        return s

    # ---- punctuation ---------------------------------------------------
    def fix_dashes(self, s):
        s = re.sub(r"\s+--\s+", " — ", s)
        s = re.sub(r"(?<=\w)\s*[—–]\s*(?=\w)", " — ", s)
        parts = s.split(" — ")
        if len(parts) == 1:
            return s
        self.log.append(f"em dash x{len(parts) - 1}")
        if len(parts) == 3:  # parenthetical pair
            return parts[0] + " (" + parts[1] + ") " + parts[2] if len(parts[1].split()) <= 6 else parts[0] + ", " + parts[1] + ", " + parts[2]
        out = parts[0]
        for nxt in parts[1:]:
            first = nxt.split()[0].lower() if nxt.split() else ""
            if len(nxt.split()) >= 4 and first in SUBJECT_WORDS and not out.rstrip().endswith(","):
                out = out.rstrip() + ". " + cap_first(nxt)
            elif len(nxt.split()) <= 6:
                out = out.rstrip() + ": " + nxt
            else:
                out = out.rstrip() + ", " + nxt
        return out

    def fix_semicolons(self, sent):
        if ";" not in sent or "&" in sent:
            return [sent]
        left, right = sent.split(";", 1)
        if len(left.split()) >= 4 and len(right.split()) >= 4:
            self.log.append("semicolon split")
            return [left.strip() + ".", cap_first(right.strip())]
        return [sent]

    # ---- sentence rhythm -----------------------------------------------
    def split_long(self, sent):
        words = sent.split()
        if len(words) < 26:
            return [sent]
        for joiner, start in ((", which means ", "That means "), (", which is why ", "That's why "),
                              (", but ", "But "), (", and ", "And "), (", so ", "So ")):
            idx = sent.find(joiner)
            while idx != -1:
                left, right = sent[:idx], sent[idx + len(joiner):]
                rw = right.split()
                ok_subject = joiner.startswith(", which") or (rw and rw[0].lower().strip("’'") in SUBJECT_WORDS)
                if len(left.split()) >= 8 and len(rw) >= 6 and ok_subject:
                    self.log.append(f"split long sentence at '{joiner.strip()}'")
                    return [left.strip() + ".", self.a(start) + right.strip()]
                idx = sent.find(joiner, idx + 1)
        return [sent]

    def apply_transition(self, sent, full_text):
        for pat, opts in TRANSITIONS:
            m = re.match(pat, sent)
            if m:
                choice = self.a(self.pick(opts))
                rest = sent[m.end():]
                if choice.endswith((": ", "? ")):
                    rest = cap_first(rest) if choice.endswith("? ") else lower_first_word(rest, full_text)
                else:
                    rest = lower_first_word(rest, full_text)
                self.log.append(f"transition: {m.group(0).strip()} -> {choice.strip()}")
                return choice + rest
        return sent

    # ---- contextual human touches ----------------------------------------
    def can_inject(self, kind, once=True):
        if self.inject_budget <= 0:
            return False
        if once and kind in self.used:
            return False
        return True

    def spend(self, kind, note):
        self.inject_budget -= 1
        self.used.add(kind)
        self.log.append(f"human touch [{kind}]: {note}")

    def inject_human(self, sents, full_text):
        out = []
        for i, s in enumerate(sents):
            # Why does X matter? Because Y.
            m = re.match(r"^([A-Z][\w\s,'’-]{2,50}?) (is|are) (?:so |very |really )?(?:important|essential|crucial|critical|vital) because (.+)$", s)
            if m and self.can_inject("why"):
                subj = lower_first_word(m.group(1), full_text)
                verb = "does" if m.group(2) == "is" else "do"
                s = self.a(f"Why {verb} {subj} matter? Because {m.group(3)}")
                self.spend("why", "rhetorical question")
                out.append(s)
                continue
            # Here's the catch: (contrast)
            m = re.match(r"^(?:But|However,|That said,) (.+)$", s)
            if m and i > 0 and len(s.split()) > 8 and self.can_inject("catch") and self.rng.random() < 0.6:
                s = self.a("Here's the catch: ") + lower_first_word(m.group(1), full_text)
                self.spend("catch", "contrast opener")
                out.append(s)
                continue
            out.append(s)
            # Sound familiar? after a struggle statement
            if re.search(r"\b(?:many|most|a lot of|plenty of|too many)\b.{0,40}\b(?:struggle|struggling|fail|failing|waste|wasting|lose|losing|spend hours|get stuck|miss)\b", s, re.I) \
                    and self.can_inject("familiar") and not s.endswith("?"):
                out.append(self.pick(STRUGGLE_REACTIONS))
                self.spend("familiar", "reader check-in")
            # reaction after a striking stat
            elif re.search(r"\b\d{2,3}(?:\.\d+)?\s?%|\b\d+(?:\.\d+)?x\b|\b\d+ times\b", s) and self.can_inject("stat") \
                    and i + 1 < len(sents) and not re.match(r"^(That|This|Let|Think)", sents[i + 1]):
                out.append(self.pick(STAT_REACTIONS))
                self.spend("stat", "reaction to a number")
        return out

    # ---- structure --------------------------------------------------------
    def split_sentences(self, para):
        protected = para
        for i, ab in enumerate(ABBREVIATIONS):
            protected = protected.replace(ab, f"§{i}§")
        parts = re.split(r"(?:(?<=[.!?])|(?<=[.!?][\"”]))\s+(?=[\"“(]?[A-Z0-9])", protected)
        res = []
        for p in parts:
            for i, ab in enumerate(ABBREVIATIONS):
                p = p.replace(f"§{i}§", ab)
            if p.strip():
                res.append(p.strip())
        return res

    def regroup(self, sents):
        """Break long paragraphs into 1-3 sentence chunks; let short punchy lines stand alone."""
        if len(sents) <= 3:
            return [sents]
        paras, cur = [], []
        target = self.rng.choice([2, 3])
        for s in sents:
            cur.append(s)
            if len(cur) >= target:
                paras.append(cur)
                cur = []
                target = self.rng.choice([2, 3])
        if cur:
            if len(cur) == 1 and paras and len(cur[0].split()) > 10:
                paras[-1].extend(cur)
            else:
                paras.append(cur)
        self.log.append(f"split paragraph of {len(sents)} sentences into {len(paras)}")
        return paras

    def process_prose(self, para):
        full = self.text
        sents = []
        for s in self.split_sentences(para):
            s = self.contractions(self.swap_phrases(self.delete_filler(s)))
            s = cap_first(s.strip())
            s = self.fix_dashes(s)
            for piece in self.fix_semicolons(s):
                sents.extend(self.split_long(piece))
        sents = [self.apply_transition(s, full) for s in sents]
        sents = self.inject_human(sents, full)
        groups = self.regroup(sents)
        return "\n\n".join(" ".join(g) for g in groups)

    def process_line_light(self, line):
        """Headings, list items, quotes: only vocabulary + contractions."""
        m = re.match(r"^(\s*(?:#{1,6}\s+|[-*+]\s+|\d+[.)]\s+|>\s*)?)(.*)$", line)
        prefix, body = m.groups()
        body = self.delete_filler(body)
        body = self.swap_phrases(body)
        if not prefix.strip().startswith("#"):
            body = self.contractions(body)
            body = self.fix_dashes(body)
        return prefix + cap_first(body) if body else line

    def run(self):
        blocks = re.split(r"\n\s*\n", self.text.strip())
        out, in_code = [], False
        for block in blocks:
            lines = block.split("\n")
            if in_code or block.lstrip().startswith("```"):
                out.append(block)
                if block.count("```") % 2 == 1:
                    in_code = not in_code
                continue
            structured = all(re.match(r"^\s*(#{1,6}\s|[-*+]\s|\d+[.)]\s|>|\|)", l) for l in lines if l.strip())
            if structured or any(l.strip().startswith("|") for l in lines):
                out.append("\n".join(self.process_line_light(l) if not l.strip().startswith("|") else l for l in lines))
            else:
                # a heading line glued to a paragraph
                head = []
                while lines and re.match(r"^\s*#{1,6}\s", lines[0]):
                    head.append(self.process_line_light(lines.pop(0)))
                prose = " ".join(l.strip() for l in lines)
                parts = head + ([self.process_prose(prose)] if prose else [])
                out.append("\n".join(parts) if head and not prose else ("\n".join(head) + "\n" + parts[-1] if head else parts[-1]))
        return cleanup("\n\n".join(out)) + "\n"


def cleanup(text):
    # never touch fenced code blocks
    parts = re.split(r"(```.*?```)", text, flags=re.S)
    return "".join(p if p.startswith("```") else _cleanup(p) for p in parts).strip()


def _cleanup(s):
    s = re.sub(r"\b(is|are|was|were)n(['’])t only\b", r"\1n\2t just", s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"\b(help|helps|helping|helped) (you|them|us|teams|users|people|customers|reps|leaders|sellers|marketers) to\b", r"\1 \2", s)
    s = re.sub(r" +([,.;:!?])", r"\1", s)
    s = re.sub(r",\s*,", ",", s)
    s = re.sub(r"\.\s*\.(?!\.)", ".", s)
    s = re.sub(r"\(\s+", "(", s)
    s = re.sub(r"\s+\)", ")", s)
    # a/an agreement after swaps
    s = re.sub(r"\b([Aa]) (?=[aeiouAEIOU]\w)(?!(?:one|use[sdr]?|user|usual|unique|uni\w*|euro\w*|once)\b)", lambda m: m.group(1) + "n ", s)
    s = re.sub(r"\b([Aa])n (?=[b-df-hj-np-tv-zB-DF-HJ-NP-TV-Z])(?!(?:hour|honest|honor|SEO|SaaS|MBA|FAQ|SMS|HR|MQL|SQL|SDR|NPS|LLM)\b)", lambda m: m.group(1) + " ", s)
    return s


# ---------------------------------------------------------------------------
# Scoring: how AI-like does the text look? (0 = human, 100 = very AI)
# ---------------------------------------------------------------------------
AI_TELLS = re.compile(r"\b(?:delve|leverag\w*|utiliz\w*|robust|seamless\w*|cutting[- ]edge|game[- ]chang\w*|comprehensive|"
                      r"meticulous\w*|pivotal|paramount|multifaceted|intricate|tapestry|realm|landscape|synerg\w*|holistic|"
                      r"furthermore|moreover|additionally|consequently|nevertheless|ultimately|in conclusion|"
                      r"it is important to note|it's important to note|in today's|ever[- ]evolving|navigat\w+ the complexities|"
                      r"unlock the (?:full )?potential|plays? a (?:crucial|vital|pivotal|key) role|empower\w*|foster\w*|"
                      r"facilitat\w*|enhanc\w*|myriad|plethora|embark\w*|testament|invaluable)\b", re.I)


def score(text):
    sents = [s for s in re.split(r"(?<=[.!?])\s+", re.sub(r"^#.*$", "", text, flags=re.M)) if len(s.split()) > 1]
    words = re.findall(r"[\w'’]+", text)
    n = max(len(words), 1)
    lengths = [len(s.split()) for s in sents] or [0]
    mean = statistics.mean(lengths)
    burst = statistics.pstdev(lengths) / mean if mean else 0
    tells = len(AI_TELLS.findall(text))
    dashes = text.count("—") + text.count(" -- ")
    contractions = len(re.findall(r"\b\w+['’](?:t|s|re|ll|ve|m|d)\b", text))
    expandable = len(re.findall(r"\b(?:do|does|is|are|can|will|was|were) not\b|\b(?:it|that|there) is\b|\b(?:you|we|they) are\b", text, re.I))
    contr_rate = contractions / max(contractions + expandable, 1)
    questions = text.count("?")

    pts = 0
    pts += min(35, tells / n * 1000 * 3)          # AI vocabulary density
    pts += min(15, dashes / n * 1000 * 3)         # em dashes
    pts += 20 * max(0, 1 - burst / 0.6)           # flat rhythm
    pts += 15 * (1 - contr_rate)                  # no contractions
    pts += 10 if mean > 22 else (5 if mean > 17 else 0)
    pts += 5 if questions == 0 else 0
    return {
        "ai_score": round(min(100, pts)),
        "words": len(words),
        "ai_tell_words": tells,
        "em_dashes": dashes,
        "avg_sentence_len": round(mean, 1),
        "burstiness": round(burst, 2),
        "contraction_rate": round(contr_rate, 2),
        "questions": questions,
    }


def report(before, after):
    rows = [("AI-likeness score (lower=better)", "ai_score"), ("AI tell words", "ai_tell_words"),
            ("Em dashes", "em_dashes"), ("Avg sentence length", "avg_sentence_len"),
            ("Burstiness (higher=more human)", "burstiness"), ("Contraction rate", "contraction_rate"),
            ("Questions", "questions"), ("Words", "words")]
    lines = ["", "=== Humanizer report ===", f"{'metric':34} {'before':>8} {'after':>8}"]
    for label, k in rows:
        lines.append(f"{label:34} {before[k]!s:>8} {after[k]!s:>8}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Humanize AI-written blog text.")
    ap.add_argument("input", help="input file, or - for stdin")
    ap.add_argument("-o", "--output", help="output file (default: <input>.humanized.md, stdout for stdin)")
    ap.add_argument("--seed", type=int, help="change for a different variation")
    ap.add_argument("--intensity", type=float, default=1.0, help="human-touch density (0.5 light, 1 normal, 2 heavy)")
    ap.add_argument("--score-only", action="store_true")
    ap.add_argument("--log", action="store_true", help="print every change made")
    args = ap.parse_args()

    text = sys.stdin.read() if args.input == "-" else open(args.input, encoding="utf-8").read()
    before = score(text)
    if args.score_only:
        print(report(before, before))
        return
    h = Humanizer(text, seed=args.seed, intensity=args.intensity)
    result = h.run()
    after = score(result)

    if args.output != "-" and (args.output or args.input != "-"):
        path = args.output or re.sub(r"(\.\w+)?$", r".humanized.md", args.input, count=1)
        open(path, "w", encoding="utf-8").write(result)
        print(f"Saved: {path}", file=sys.stderr)
    else:
        sys.stdout.write(result)
    if args.log:
        print("\n".join("  - " + l for l in h.log), file=sys.stderr)
    print(report(before, after), file=sys.stderr)


if __name__ == "__main__":
    main()
