#!/usr/bin/env python3
"""
Blog Humanizer v2: rewrites AI-sounding blog drafts into human-sounding B2B prose.

Rule-based, no AI calls, Python 3 standard library only. The rules come from:
  * Kobak et al. 2024, "Delving into LLM-assisted writing ... through excess vocabulary"
    (15M PubMed abstracts: words like delves, showcasing, underscores, crucial)
  * Paech et al. 2026 (ICLR), "Antislop" + the slop-forensics corpus of 10 models:
    data/ai_lexicon.json holds 3,696 words weighted by how much more often AI uses them
  * Wikipedia "Signs of AI writing" (serves as, testament, pivotal role, -ing tails, em dashes)
  * stop-slop (hardikpandya): throat-clearing, binary contrasts, intensifier adverbs
  * Style of human B2B writers (Backlinko, MKT1, Zapier, Salesforce, Substack)

Pipeline per run:
  1. Protect URLs, links, inline code, emails and code blocks
  2. Per sentence: cut filler -> fix AI structures -> swap AI words (inflection-aware)
     -> contractions -> em dashes / semicolons -> split long sentences -> spoken transitions
  3. Guard every sentence: numbers, names, negations, brackets, placeholders and a set of
     grammar checks must hold, else the sentence falls back to a safer version or the original
  4. Add a few human touches only where context fits, and vary paragraph rhythm
  5. Build several variants and keep the one the detector scores as most human

Usage:
  python3 humanizer.py draft.md                # writes draft.humanized.md, prints report
  python3 humanizer.py draft.md -o out.md --log
  cat draft.md | python3 humanizer.py -        # stdin -> stdout
  python3 humanizer.py draft.md --variants 12  # search harder for the most human variant
  python3 humanizer.py draft.md --score-only   # detector report only
  python3 humanizer.py draft.md --explain      # most AI-sounding sentences in the draft
"""

import argparse
import hashlib
import json
import math
import os
import random
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PH_OPEN, PH_CLOSE = "", ""


def _load(name, default):
    try:
        with open(os.path.join(HERE, "data", name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


LEXICON = _load("ai_lexicon.json", {"words": {}})["words"]
DETECTOR = _load("detector.json", None)

# ---------------------------------------------------------------------------
# 1. Filler to delete outright
# ---------------------------------------------------------------------------
DELETE_PATTERNS = [
    r"In today['’]s (?:[\w-]+ ){0,4}(?:world|landscape|age|era|environment|economy|market|climate),\s*",
    r"In an? (?:increasingly )?(?:[\w-]+ ){0,3}(?:world|landscape|age|era|environment) (?:where|of|characterized by) [^,]{0,70},\s*",
    r"In an increasingly (?:[\w-]+ ){1,2}(?:world|landscape|environment|market),\s*",
    r"In an era (?:of|where|characterized by|defined by) [^,]{0,70},\s*",
    r"It(?: is|['’]s) (?:important|worth|crucial|essential|key|vital) to (?:note|remember|mention|highlight|recognize|understand|point out|emphasize|acknowledge) that\s+",
    r"It(?: is|['’]s) (?:important|worth|crucial|essential) to (?:note|remember|mention|highlight)(?:,)?\s+",
    r"It(?: is|['’]s) worth noting(?: that)?,?\s+",
    r"It goes without saying that\s+", r"Needless to say,\s*", r"It should be noted that\s+",
    r"Notably,\s*", r"Interestingly,\s*", r"Indeed,\s*", r"Essentially,\s*", r"Fundamentally,\s*",
    r"Crucially,\s*", r"Undoubtedly,\s*", r"Unsurprisingly,\s*", r"Admittedly,\s*",
    r"(?:Simply put|Put simply),\s*(?=\w)", r"As (?:we|you) can see,\s*", r"As mentioned (?:earlier|above|before|previously),\s*",
    r"At its core,\s*", r"In many ways,\s*", r"Make no mistake,\s*", r"Let me be clear:?\s*",
    r"(?:Moving|Going) forward,\s*", r"In the grand scheme of things,\s*", r"When all is said and done,\s*",
]
# Whole sentences that announce importance without saying anything (stop-slop "vague declaratives")
EMPTY_SENTENCES = re.compile(
    r"^(?:The (?:implications|stakes|consequences|benefits|possibilities|opportunities) (?:are|is) "
    r"(?:significant|high|real|enormous|endless|immense|profound|vast|clear)|"
    r"The possibilities are endless|The future is bright|The choice is clear|"
    r"(?:This|That|It) (?:is|was) (?:no small feat|a game[- ]changer)|Let that sink in|Full stop|Period)[.!]$", re.I)

# ---------------------------------------------------------------------------
# 2. Structures (Wikipedia + stop-slop). Applied before word swaps.
# ---------------------------------------------------------------------------
STRUCTURES = [
    # serves as / stands as  ->  is
    (r"\b(serves|stands) as (an?|the|one of)\b", lambda m: match_case(m.group(1), "is") + " " + m.group(2)),
    (r"\b(serve|stand) as (an?|the|one of)\b", lambda m: match_case(m.group(1), "be") + " " + m.group(2)),
    (r"\b(served|stood) as (an?|the|one of)\b", lambda m: match_case(m.group(1), "was") + " " + m.group(2)),
    # not only / not just X but (also) Y  ->  X and Y   (short, comma-free parts only)
    (r"\bnot (?:only|just) ((?:[\w'’-]+ ){0,4}[\w'’-]+),? but also ((?:[\w'’-]+ ){0,5}[\w'’-]+)", r"\1 and \2"),
    # trailing -ing clauses that add fake analysis: ", highlighting the importance of X."
    (r",\s+(?:highlighting|underscoring|emphasizing|emphasising|reflecting|symbolizing|showcasing|illustrating|demonstrating|signaling|signalling|reinforcing) "
     r"(?:the |its |their |our |a |an )?(?:importance|significance|value|need|power|role|commitment|potential|growing|broader|critical|pivotal|enduring|ongoing)\b[^.!?]{0,70}(?=[.!?]$)", ""),
    # ", ensuring that your team stays aligned."  ->  ". That way, your team stays aligned."
    (r",\s+ensuring(?: that)? ((?:you|your \w+|the \w+|our \w+|their \w+|teams?|everyone|it|they|we|customers|users) [a-z]+\b)",
     lambda m: ". That way, " + m.group(1)),
    # ", allowing teams to move faster." -> ", so teams can move faster."
    (r",\s+(?:allowing|enabling) (you|users|teams|companies|businesses|marketers|us|them|people|customers|reps|sellers|leaders|managers) to\b",
     lambda m: ", so " + m.group(1) + " can"),
    (r",\s+thereby\s+", ", "),
    (r"\bnavigat(e|es|ed|ing) (the|your|their|our) (product|app|platform|tool|interface|dashboard|site|software)\b",
     lambda m: {"e": "figure out", "es": "figures out", "ed": "figured out", "ing": "figuring out"}[m.group(1).lower()] + " " + m.group(2) + " " + m.group(3)),
    (r"\bexplor(e|es|ed|ing) (the|your|their|our) (product|app|platform|tool|software|features)\b",
     lambda m: {"e": "try", "es": "tries", "ed": "tried", "ing": "trying"}[m.group(1).lower()] + " " + m.group(2) + " " + m.group(3)),
    (r"\ba strategic imperative\b", "a must"),
    # hedges
    (r"\b(can|could|may|might) potentially\b", r"\1"),
    (r"\b(?:arguably|undeniably|unquestionably) ", ""),
    # intensifier adverbs (stop-slop): only mid-sentence before a lowercase word
    (r"(?<=\w )(?:truly|genuinely|fundamentally|inherently|incredibly|remarkably|profoundly|undeniably) (?=[a-z])", ""),
]

# ---------------------------------------------------------------------------
# 3. Inflection-aware verb swaps: (forms, replacements, required-following-context)
#    forms/replacements order: base, 3rd person -s, past, participle, -ing
# ---------------------------------------------------------------------------
_WHO = "(?P<who>you|users|teams|companies|businesses|marketers|us|them|people|customers|reps|sellers|leaders|managers|employees|staff|organizations)"
_ROLE = "(?:crucial|vital|key|pivotal|significant|important|critical|central|major|instrumental)"


def _v(base, s, past, pp, ing):
    return [base, s, past, pp, ing]


VERBS = {
    "leverage": (_v("leverage", "leverages", "leveraged", "leveraged", "leveraging"), _v("use", "uses", "used", "used", "using"),
                 r" (?!(?:is|was|in|of|over|and|for|to|with|when|that|on|at|as|or)\b(?!-))[\w\"“(-]"),
    "utilize": (_v("utilize", "utilizes", "utilized", "utilized", "utilizing"), _v("use", "uses", "used", "used", "using"), None),
    "utilise": (_v("utilise", "utilises", "utilised", "utilised", "utilising"), _v("use", "uses", "used", "used", "using"), None),
    "harness": (_v("harness", "harnesses", "harnessed", "harnessed", "harnessing"), _v("use", "uses", "used", "used", "using"),
                r" (?:the|your|its|this|these|AI|data|their|our)\b"),
    "enhance": (_v("enhance", "enhances", "enhanced", "enhanced", "enhancing"), _v("improve", "improves", "improved", "improved", "improving"), None),
    "foster": (_v("foster", "fosters", "fostered", "fostered", "fostering"), _v("build", "builds", "built", "built", "building"), None),
    "cultivate": (_v("cultivate", "cultivates", "cultivated", "cultivated", "cultivating"), _v("build", "builds", "built", "built", "building"), None),
    "facilitate": (_v("facilitate", "facilitates", "facilitated", "facilitated", "facilitating"), _v("support", "supports", "supported", "supported", "supporting"), None),
    "empower": (_v("empower", "empowers", "empowered", "empowered", "empowering"), _v("help", "helps", "helped", "helped", "helping"), r" \w+ to\b"),
    "ensure": (_v("ensure", "ensures", "ensured", "ensured", "ensuring"), _v("make sure", "makes sure", "made sure", "made sure", "making sure"), None),
    "commence": (_v("commence", "commences", "commenced", "commenced", "commencing"), _v("start", "starts", "started", "started", "starting"), None),
    "assist": (_v("assist", "assists", "assisted", "assisted", "assisting"), _v("help", "helps", "helped", "helped", "helping"),
               r" (?:you|with|in|them|teams|users|customers|us)\b"),
    "demonstrate": (_v("demonstrate", "demonstrates", "demonstrated", "demonstrated", "demonstrating"), _v("show", "shows", "showed", "shown", "showing"), None),
    "showcase": (_v("showcase", "showcases", "showcased", "showcased", "showcasing"), _v("show", "shows", "showed", "shown", "showing"), None),
    "underscore": (_v("underscore", "underscores", "underscored", "underscored", "underscoring"), _v("show", "shows", "showed", "shown", "showing"), None),
    "exemplify": (_v("exemplify", "exemplifies", "exemplified", "exemplified", "exemplifying"), _v("show", "shows", "showed", "shown", "showing"), None),
    "elevate": (_v("elevate", "elevates", "elevated", "elevated", "elevating"), _v("improve", "improves", "improved", "improved", "improving"),
                r" (?:your|the|their|our|its|this)\b"),
    "revolutionize": (_v("revolutionize", "revolutionizes", "revolutionized", "revolutionized", "revolutionizing"), _v("change", "changes", "changed", "changed", "changing"), None),
    "reshape": (_v("reshape", "reshapes", "reshaped", "reshaped", "reshaping"), _v("change", "changes", "changed", "changed", "changing"), None),
    "navigate": (_v("navigate", "navigates", "navigated", "navigated", "navigating"), _v("handle", "handles", "handled", "handled", "handling"),
                 r" (?:the|these|this|those|a|an|its|your|their|our|complex|new|today|tough|difficult|uncertain|changing|market|regulatory)\b(?! (?:menu|page|tab|site|app|dashboard|settings|sidebar|link)\b)"),
    "mitigate": (_v("mitigate", "mitigates", "mitigated", "mitigated", "mitigating"), _v("reduce", "reduces", "reduced", "reduced", "reducing"), None),
    "exacerbate": (_v("exacerbate", "exacerbates", "exacerbated", "exacerbated", "exacerbating"), _v("worsen", "worsens", "worsened", "worsened", "worsening"), None),
    "amplify": (_v("amplify", "amplifies", "amplified", "amplified", "amplifying"), _v("boost", "boosts", "boosted", "boosted", "boosting"), None),
    "underpin": (_v("underpin", "underpins", "underpinned", "underpinned", "underpinning"), _v("support", "supports", "supported", "supported", "supporting"), None),
    "erode": (_v("erode", "erodes", "eroded", "eroded", "eroding"), _v("wear down", "wears down", "wore down", "worn down", "wearing down"), None),
    "encompass": (_v("encompass", "encompasses", "encompassed", "encompassed", "encompassing"), _v("cover", "covers", "covered", "covered", "covering"), None),
    "encapsulate": (_v("encapsulate", "encapsulates", "encapsulated", "encapsulated", "encapsulating"), _v("sum up", "sums up", "summed up", "summed up", "summing up"), None),
    "necessitate": (_v("necessitate", "necessitates", "necessitated", "necessitated", "necessitating"), _v("call for", "calls for", "called for", "called for", "calling for"), None),
    "demystify": (_v("demystify", "demystifies", "demystified", "demystified", "demystifying"), _v("explain", "explains", "explained", "explained", "explaining"), None),
    "democratize": (_v("democratize", "democratizes", "democratized", "democratized", "democratizing"), _v("open up", "opens up", "opened up", "opened up", "opening up"), None),
    "embody": (_v("embody", "embodies", "embodied", "embodied", "embodying"), _v("capture", "captures", "captured", "captured", "capturing"), None),
    "emphasize": (_v("emphasize", "emphasizes", "emphasized", "emphasized", "emphasizing"), _v("stress", "stresses", "stressed", "stressed", "stressing"), None),
    "solidify": (_v("solidify", "solidifies", "solidified", "solidified", "solidifying"), _v("lock in", "locks in", "locked in", "locked in", "locking in"), None),
    "minimize": (_v("minimize", "minimizes", "minimized", "minimized", "minimizing"), _v("cut", "cuts", "cut", "cut", "cutting"),
                 r" (?:the|your|their|our|its|risk|costs?|waste|errors?|downtime|churn|friction|delays?)\b"),
    "hinder": (_v("hinder", "hinders", "hindered", "hindered", "hindering"), _v("slow down", "slows down", "slowed down", "slowed down", "slowing down"), None),
    "safeguard": (_v("safeguard", "safeguards", "safeguarded", "safeguarded", "safeguarding"), _v("protect", "protects", "protected", "protected", "protecting"),
                  r" (?:the|your|their|our|its|against|data|customer|sensitive)\b"),
    "transcend": (_v("transcend", "transcends", "transcended", "transcended", "transcending"), _v("go beyond", "goes beyond", "went beyond", "gone beyond", "going beyond"), None),
    "posit": (_v("posit", "posits", "posited", "posited", "positing"), _v("argue", "argues", "argued", "argued", "arguing"), None),
    "delve": (_v("delve", "delves", "delved", "delved", "delving"), _v("dig", "digs", "dug", "dug", "digging"), r" (?:into|deeper)\b"),
    "grapple": (_v("grapple", "grapples", "grappled", "grappled", "grappling"), _v("struggle", "struggles", "struggled", "struggled", "struggling"), r" with\b"),
    "resonate": (_v("resonate", "resonates", "resonated", "resonated", "resonating"), _v("connect", "connects", "connected", "connected", "connecting"), r" with\b"),
    "hinge": (_v("hinge", "hinges", "hinged", "hinged", "hinging"), _v("depend", "depends", "depended", "depended", "depending"), r" on\b"),
    "embark": (_v("embark", "embarks", "embarked", "embarked", "embarking"), _v("start", "starts", "started", "started", "starting"), r" on\b"),
    "equip": (_v(f"equip {_WHO} with", f"equips {_WHO} with", f"equipped {_WHO} with", f"equipped {_WHO} with", f"equipping {_WHO} with"),
              _v("give {who}", "gives {who}", "gave {who}", "given {who}", "giving {who}"), None),
    "shed_light": (_v("shed light on", "sheds light on", "shed light on", "shed light on", "shedding light on"), _v("explain", "explains", "explained", "explained", "explaining"), None),
    "pave_way": (_v("pave the way for", "paves the way for", "paved the way for", "paved the way for", "paving the way for"),
                 _v("open the door to", "opens the door to", "opened the door to", "opened the door to", "opening the door to"), None),
    "unlock_full": (_v("unlock the full potential of", "unlocks the full potential of", "unlocked the full potential of", "unlocked the full potential of", "unlocking the full potential of"),
                    _v("get the most out of", "gets the most out of", "got the most out of", "gotten the most out of", "getting the most out of"), None),
    "unlock_pot": (_v("unlock the (?:true |hidden )?(?:potential|power|value) of", "unlocks the (?:true |hidden )?(?:potential|power|value) of", "unlocked the (?:true |hidden )?(?:potential|power|value) of",
                      "unlocked the (?:true |hidden )?(?:potential|power|value) of", "unlocking the (?:true |hidden )?(?:potential|power|value) of"),
                   _v("get more out of", "gets more out of", "got more out of", "gotten more out of", "getting more out of"), None),
    "harness_power": (_v("harness the power of", "harnesses the power of", "harnessed the power of", "harnessed the power of", "harnessing the power of"),
                      _v("use", "uses", "used", "used", "using"), None),
    "dive_deep": (_v("dive deep into", "dives deep into", "dove deep into", "dived deep into", "diving deep into"), _v("dig into", "digs into", "dug into", "dug into", "digging into"), None),
    "play_role": (_v(f"play an? {_ROLE} role in", f"plays an? {_ROLE} role in", f"played an? {_ROLE} role in", f"played an? {_ROLE} role in", f"playing an? {_ROLE} role in"),
                  _v("be a big part of", "is a big part of", "was a big part of", "been a big part of", "being a big part of"), None),
    "informed": (_v("make (?:more )?informed decisions", "makes (?:more )?informed decisions", "made (?:more )?informed decisions", "made (?:more )?informed decisions", "making (?:more )?informed decisions"),
                 _v("make better decisions", "makes better decisions", "made better decisions", "made better decisions", "making better decisions"), None),
    "extend_beyond": (_v("extend (?:far )?beyond", "extends (?:far )?beyond", "extended (?:far )?beyond", "extended (?:far )?beyond", "extending (?:far )?beyond"),
                      _v("go well beyond", "goes well beyond", "went well beyond", "gone well beyond", "going well beyond"), None),
    "stay_ahead": (_v("stay ahead of the curve", "stays ahead of the curve", "stayed ahead of the curve", "stayed ahead of the curve", "staying ahead of the curve"),
                   _v("stay ahead", "stays ahead", "stayed ahead", "stayed ahead", "staying ahead"), None),
    "contribute": (_v("contribute", "contributes", "contributed", "contributed", "contributing"), _v("add", "adds", "added", "added", "adding"), r" to\b"),
    "explore": (_v("explore", "explores", "explored", "explored", "exploring"), _v("look at", "looks at", "looked at", "looked at", "looking at"),
                r" (?:the|how|what|why|ways|new|different|these|this|those|options|its|their|your|our|a|an)\b"),
    "implement": (_v("implement", "implements", "implemented", "implemented", "implementing"), _v("roll out", "rolls out", "rolled out", "rolled out", "rolling out"),
                  r" (?:a|an|the|new|these|this|those|your|their|our|changes|tools|AI|automation|policies|processes|systems|strategies)\b"),
    "identify": (_v("identify", "identifies", "identified", "identified", "identifying"), _v("spot", "spots", "spotted", "spotted", "spotting"),
                 r" (?:the|new|key|potential|common|which|where|what|patterns|risks|trends|opportunities|gaps|issues|problems|areas|bottlenecks|a|an)\b"),
    "seek_to": (_v("seek to", "seeks to", "sought to", "sought to", "seeking to"), _v("try to", "tries to", "tried to", "tried to", "trying to"), None),
    "reflect": (_v("reflect", "reflects", "reflected", "reflected", "reflecting"), _v("show", "shows", "showed", "shown", "showing"),
                r" (?:the|a|an|how|its|their|our|your|this|these|that|growing|broader|changing|what)\b"),
    "highlight": (_v("highlight", "highlights", "highlighted", "highlighted", "highlighting"), _v("show", "shows", "showed", "shown", "showing"),
                  r" (?:the|how|why|a|an|its|their|our|your|this|these|that|key|what)\b"),
    "require": (_v("require", "requires", "required", "required", "requiring"), _v("need", "needs", "needed", "needed", "needing"),
                r" (?:a|an|the|more|less|some|careful|time|effort|new|both|you|teams|companies|real|clear|strong|ongoing|significant)\b"),
    "impact_v": (_v("impact", "impacts", "impacted", "impacted", "impacting"), _v("affect", "affects", "affected", "affected", "affecting"),
                 r" (?:the|your|our|their|its|how|whether|sales|revenue|growth|performance|productivity|customers|users|teams|business)\b"),
    "embrace": (_v("embrace", "embraces", "embraced", "embraced", "embracing"), _v("adopt", "adopts", "adopted", "adopted", "adopting"),
                r" (?:AI|automation|new tools|new technology|technology|digital)\b"),
    "address_v": (_v("address", "addresses", "addressed", "addressed", "addressing"), _v("tackle", "tackles", "tackled", "tackled", "tackling"),
                  r" (?:these|the|this|those|your|their|our|common|key|such|any|real|specific)? ?(?:challenges|issues|concerns|problems|gaps|needs|risks|questions|pain points|objections)\b"),
    "allow_to": (_v(f"(?:allow|enable) {_WHO} to", f"(?:allows|enables) {_WHO} to", f"(?:allowed|enabled) {_WHO} to", f"(?:allowed|enabled) {_WHO} to", f"(?:allowing|enabling) {_WHO} to"),
                 _v("let {who}", "lets {who}", "let {who}", "let {who}", "letting {who}"), None),
}
PARTICIPLE_CUE = re.compile(r"(?:\b(?:has|have|had|been|be|being|is|are|was|were|get|got|gets)|['’](?:ve|s|d))\s+(?:\w+ly\s+)?$", re.I)

# Fixed words and phrases. value: str, list of options, backref string, or callable(match)
PHRASES = [
    (r"In the (?:ever[- ]evolving|rapidly evolving|ever[- ]changing|fast[- ]paced|dynamic|modern|digital) (?:world|landscape|realm|space|age) of", "In"),
    (r"In this (?:article|blog post|blog|post|guide), we will (?:explore|discuss|delve into|examine|look at|dive into|cover|unpack)", "In this post, we'll walk through"),
    (r"In this (?:article|blog post|blog|post|guide), (?:we|I) (?:explore|discuss|examine|unpack)", "In this post, we'll walk through"),
    (r"This (?:article|blog post|guide|post) (?:will )?(?:explores?|discuss(?:es)?|examines?|delves? into|dives? into)", "This post walks through"),
    (r"Let(?: us|['’]s) (?:delve|dive) (?:deeper |deep )?into", "Let's dig into"),
    (r"Let(?: us|['’]s) take a (?:closer |deeper )?look at", "Let's look at"),
    (r"Let(?: us|['’]s) explore", "Let's look at"),
    (r"a deep dive into", "a close look at"),
    (r"(?:is|are) a testament to", lambda m: "proves" if m.group(0).lower().startswith("is") else "prove"),
    (r"a testament to", "proof of"),
    (r"at the forefront of", "leading"), (r"a key driver of", "a big driver of"), (r"a wealth of", "a lot of"),
    (r"valuable insights", "useful insights"),
    (r"(?:a )?myriad (?:of )?", "tons of "), (r"a plethora of", "a ton of"), (r"an array of", "a bunch of"),
    (r"a (?:wide|diverse|broad|vast) (?:range|variety|array|spectrum) of", ["all kinds of", "lots of", "a wide mix of"]),
    (r"the complexities of", "the hard parts of"), (r"complexities", "messy details"),
    (r"inextricably (linked|tied|connected)", r"closely \1"),
    (r"tailored to", "built for"), (r"tailored", "custom"),
    (r"characterized by", "marked by"), (r"fraught with", "full of"), (r"fueled by", "driven by"),
    (r"in order to", "to"), (r"prior to", "before"), (r"due to the fact that", "because"), (r"in the event that", "if"),
    (r"at this point in time", "right now"), (r"with (?:regard|respect) to|in regards? to", "about"),
    (r"in today['’]s (?:digital )?(?:age|era|world)", "today"), (r"very unique", "unique"),
    (r"(?:several|numerous|multiple|various) (ways|reasons|benefits|strategies|tips|steps|factors|options|tools)", r"a few \1"),
    (r"one of the most (?:important|crucial|critical|essential|significant|pivotal)", "one of the biggest"),
    (r"It(?: is|['’]s) (?:crucial|essential|vital|imperative|paramount) (?:for (?:you|businesses|teams|companies|marketers|organizations|leaders) )?to", "You need to"),
    (r"(?:is|are) (?:essential|crucial|vital|paramount|pivotal) for",
     lambda m: "matters for" if m.group(0).lower().startswith("is") else "matter for"),
    (r"one must", "you have to"), (r"one should", "you should"), (r"one can", "you can"),
    (r"it is recommended (?:that you|to)", "you'll want to"),
    (r"(digital|marketing|business|SaaS|B2B|tech|technology|sales|AI|media|retail|security|threat) landscape", r"\1 world"),
    (r"significantly (more|less|better|worse|higher|lower|faster|slower|larger|smaller|easier|harder|cheaper)", r"much \1"),
    (r"significantly (?=(?:improve|boost|reduce|increase|cut|lower|raise|speed|shorten|grow|drop|rise)\w*)", "sharply "),
    (r"(to|can|could|will|must|should|you) effectively (?=[a-z])", r"\1 "),
    (r"a mere", "just"), (r"merely", "just"),
    (r"increasingly (?=[a-z])", "more and more "),
    (r"(?<=[a-z] )ultimately (?=[a-z])", "eventually "),
    (r"the (current|modern|changing|new|today's|crowded) landscape", r"the \1 market"),
    (r"a cornerstone of", "a big part of"), (r"the cornerstone of", "the base of"),
    (r"valuable (information|data|resources?|tools?|lessons|feedback|advice|tips|context)", r"useful \1"),
    (r"Here['’]s (?:a|an|the) (?:detailed|quick|brief|comprehensive|step-by-step|closer|thorough) (?:analysis|breakdown|overview|guide|look|explanation)(?: of [^:.]{1,40})?:", "Here's how it breaks down."),
    # single words (ratios from slop-forensics vs wordfreq)
    (r"multi-?faceted", ["layered", "tricky"]), (r"intricate", "detailed"), (r"foundational", "basic"),
    (r"robust", ["solid", "strong"]), (r"seamlessly", "smoothly"), (r"seamless", ["smooth", "easy"]),
    (r"cutting[- ]edge", ["modern", "new"]), (r"state[- ]of[- ]the[- ]art", "modern"),
    (r"game[- ]changers", "big deals"), (r"game[- ]changer", "big deal"), (r"game[- ]changing", ["huge", "major"]),
    (r"transformative (?=power|potential|impact|effect|results?)", "real "), (r"transformative", "major"),
    (r"comprehensive", ["complete", "thorough"]), (r"meticulous(?=\b)", "careful"), (r"meticulously", "carefully"),
    (r"pivotal", "key"), (r"paramount", "critical"), (r"crucial", ["important", "key"]),
    (r"ever[- ]evolving", "always-changing"), (r"rapidly evolving", "fast-changing"), (r"evolving", "changing"),
    (r"holistic", "big-picture"), (r"synergy", "teamwork"), (r"synergies", "wins"), (r"synergistic", "combined"),
    (r"tapestry", "mix"), (r"realm", "world"), (r"interplay", "relationship"), (r"cornerstone", "core"),
    (r"advancements", "advances"), (r"methodologies", "methods"), (r"underpinnings", "roots"),
    (r"nuanced", "detailed"), (r"nuances", "details"), (r"disparities", "gaps"), (r"inefficiencies", "waste"),
    (r"interconnected", "connected"), (r"intertwined", "linked"), (r"enduring", "lasting"), (r"unwavering", "steady"),
    (r"equitable", "fair"), (r"profoundly", "deeply"), (r"profound", "deep"), (r"burgeoning", "growing"),
    (r"pervasive", "widespread"), (r"impactful", "effective"), (r"tangible", "real"), (r"compelling", "strong"),
    (r"overarching", "main"), (r"trajectory", "path"), (r"vibrant", "lively"), (r"adaptable", "flexible"),
    (r"cohesive", "tight-knit"), (r"rigorous", "careful"), (r"indispensable", "essential"),
    (r"endeavou?rs?", "efforts"), (r"optimal", "best"), (r"invaluable", "really useful"),
    (r"boasts", "has"), (r"numerous", "many"), (r"the majority of", "most"), (r"individuals", "people"),
    (r"approximately", ["about", "roughly"]), (r"additional", ["extra", "more"]), (r"subsequently", "then"),
    (r"utilization|utilisation", "use"), (r"broader", "wider"), (r"manifests", "shows up"),
    (r"particularly", "especially"), (r"typically", "usually"), (r"primarily", "mainly"), (r"primary", "main"),
    (r"substantial", "big"), (r"substantially", "a lot"), (r"immense", "huge"), (r"vast", "huge"), (r"rapid", "fast"), (r"rapidly", "quickly"),
    (r"sophisticated", "advanced"), (r"contemporary", "modern"), (r"innovative", ["new", "fresh"]),
    (r"vital", "key"), (r"essential(?=\s+[a-z])", "key"), (r"fundamental", "basic"), (r"meaningful", "real"),
    (r"narratives", "stories"), (r"narrative", "story"), (r"limitations", "limits"), (r"components", "parts"),
    (r"emphasis", "focus"), (r"outcomes", "results"), (r"implementation", "rollout"),
    (r"significant(?= (?:\w+ )?(?:impact|role|growth|increase|decrease|savings|gains|improvement|changes?|challenges?|portion|amount|number|share))", "big"),
]

# ---------------------------------------------------------------------------
# 4. Sentence-start transitions. Options ending in "?" are fragment questions, a newer
#    AI tell when overused, so they share a small budget.
# ---------------------------------------------------------------------------
TRANSITIONS = [
    (r"(?:Furthermore|Moreover|Additionally|In addition|What is more|What's more),\s*", ["Plus, ", "On top of that, ", "And ", "Also, "]),
    (r"(?:Consequently|Therefore|Thus|Hence|Accordingly),\s*", ["So ", "So, "]),
    (r"(?:Nevertheless|Nonetheless|Notwithstanding),\s*", ["Still, ", "Even so, "]),
    (r"However,\s*", ["But ", "But ", "That said, ", "Still, "]),
    (r"(?:Ultimately|In the final analysis),\s*", ["In the end, ", "When it comes down to it, "]),
    (r"(?:In conclusion|To conclude|In summary|To summarize|To sum up|In essence|In closing),\s*", ["In short, ", "So, "]),
    (r"Overall,\s*", ["All in all, ", "Overall, "]),
    (r"Importantly,\s*", ["Also, ", "And "]),
    (r"(?:The truth|The reality|The fact of the matter|The uncomfortable truth) is(?: that)?,?\s*", ["Truth is, ", "In practice, "]),
    (r"In reality,\s*", ["In practice, ", "In real life, "]),
    (r"This means(?: that)?\s+", ["In other words, ", "That means "]),
    (r"This is because\s+", ["That's because "]),
    (r"This is why\s+", ["That's why "]),
    (r"This is (?=(?:a|an|the|where|what|how|exactly|especially|also|not|why|because)\b)", ["That's ", "This is ", "It's "]),
    (r"This (?=(?:helps|lets|means|makes|gives|keeps|saves|cuts|frees|turns)\b)", ["That ", "This "]),
    (r"As a result,\s*", ["So ", "As a result, "]),
    (r"For (?:example|instance),\s*", ["For example, ", "For instance, ", "For example, "]),
    (r"The key is to\s+", ["The trick is to "]),
    (r"The key takeaway (?:here )?is(?: that)?\s+", ["The main takeaway is "]),
    (r"First and foremost,\s*", ["First, "]), (r"Last but not least,\s*", ["Finally, "]),
    (r"Similarly,\s*", ["Similarly, ", "Likewise, "]),
    (r"By (?:doing so|implementing (?:these|this) (?:strategies|steps|tips|practices)),\s*", ["Do this and ", "That way, "]),
]
STAT_REACTIONS = ["That's a big number.", "That's not a small gap."]
STRUGGLE_REACTIONS = ["Sound familiar?"]

COMMON_STARTS = set("""
a an the this that these those it its they them their there here we our you your i me my he she his her what when where
why how which who most many some all any each every no not one two three few more less much other another such so but
and or if then once while because since although though as at by for from in into of on onto to with without about after
before during over under up down out companies businesses teams marketers sales customers users people buyers leaders
brands founders reps sellers managers agencies organizations data content email leadership traditional modern
""".split())
SUBJECT_WORDS = set("""
it this that they we you i he she these those there the most many some our your their its each every no people teams
companies customers buyers users leaders marketers managers reps
""".split())
PRONOUN_SUBJECTS = {"it", "this", "that", "they", "we", "you", "i", "he", "she", "there", "these", "those"}
ABBREVIATIONS = ["e.g.", "i.e.", "etc.", "vs.", "Mr.", "Mrs.", "Ms.", "Dr.", "Inc.", "Ltd.", "Co.", "U.S.", "U.K.", "St.", "No.",
                 "approx.", "Jan.", "Feb.", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."]
NEGATION = re.compile(r"\b(?:not|no|never|none|nothing|nobody|neither|nor|without|cannot)\b|n['’]t\b", re.I)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def match_case(src, repl):
    if not repl:
        return repl
    if len(src) > 1 and src.isupper() and src.isalpha():
        return repl.upper()
    if src[:1].isupper():
        return repl[0].upper() + repl[1:]
    if src[:1].islower() and repl[:1].isupper() and not repl[1:2].isupper() and not re.match(r"I\b|I['’]", repl):
        return repl[0].lower() + repl[1:]
    return repl


def cap_first(s):
    m = re.search(r"[A-Za-z" + PH_OPEN + "]", s)
    if not m or s[m.start()] == PH_OPEN:
        return s
    i = m.start()
    return s[:i] + s[i].upper() + s[i + 1:]


SMALL_WORDS = {"a", "an", "the", "and", "but", "or", "for", "nor", "on", "at", "to", "by", "of", "in", "up", "as", "vs", "via"}


def title_case_like(old, new):
    """If the original heading is Title Case, title-case the rewritten one too."""
    long_words = [w for w in re.findall(r"[A-Za-z][\w'’-]*", old) if len(w) > 3]
    if not long_words or sum(w[0].isupper() for w in long_words) / len(long_words) < 0.6:
        return new
    out = []
    for i, w in enumerate(new.split(" ")):
        out.append(w if (i and w.lower() in SMALL_WORDS) or not w[:1].islower() else w[0].upper() + w[1:])
    return " ".join(out)


def protect(text):
    """Swap URLs, links, inline code, emails and HTML tags for placeholders."""
    store = []

    def keep(m):
        store.append(m.group(0))
        return f"{PH_OPEN}{len(store) - 1}{PH_CLOSE}"
    pat = re.compile(r"`[^`\n]+`|!?\[[^\]\n]*\]\([^)\s]+\)|https?://\S+[\w/]|www\.\S+[\w/]|[\w.+-]+@[\w-]+\.[\w.]+|<[^>\n]+>")
    return pat.sub(keep, text), store


def restore(text, store):
    return re.sub(PH_OPEN + r"(\d+)" + PH_CLOSE, lambda m: store[int(m.group(1))], text)


# ---------------------------------------------------------------------------
# Style features: shared by score(), the detector and tools/train_detector.py
# ---------------------------------------------------------------------------
FUNCTION_WORDS = ["the", "of", "and", "to", "a", "in", "that", "is", "it", "you", "i", "we", "this", "for", "with", "as",
                  "but", "so", "or", "not", "be", "are", "can", "will", "more", "they", "their", "by", "its", "just"]
OPENERS_AI = re.compile(r"^(?:Furthermore|Moreover|Additionally|In addition|Consequently|Therefore|Thus|Hence|However|"
                        r"Ultimately|In conclusion|Overall|Notably|Importantly|Essentially|Indeed|Nevertheless)\b")
TELL_PHRASES = re.compile(r"\b(?:plays? an? (?:crucial|vital|key|pivotal|significant|important|critical) role|serves as|stands as|"
                          r"a testament to|not only\b[^.]{0,60}\bbut also|it is (?:important|worth|crucial) to note|in today['’]s|"
                          r"ever[- ]evolving|make informed decisions|extends? (?:far )?beyond|valuable insights|"
                          r"navigat\w+ the complexities|unlock\w* the (?:full )?potential|in an era of|at the forefront)\b", re.I)


def split_sentences_plain(text):
    text = re.sub(r"^\s*#.*$", "", text, flags=re.M)
    text = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", text, flags=re.M)
    parts = re.split(r"(?<=[.!?])[\"”’)]?\s+|\n{2,}", text)
    return [p.strip() for p in parts if len(p.split()) > 1]


def features(text):
    sents = split_sentences_plain(text)
    low = [t.lower() for t in re.findall(r"[A-Za-z][a-z'’]*|[A-Z]+", text)]
    n = max(len(low), 1)
    per100 = lambda c: 100.0 * c / n
    L = [len(s.split()) for s in sents] or [0]
    mean = statistics.mean(L)
    sd = statistics.pstdev(L)
    lex_hits = [LEXICON[w] for w in low if w in LEXICON]
    contractions = len(re.findall(r"\b\w+['’](?:t|s|re|ll|ve|m|d)\b", text))
    expandable = len(re.findall(r"\b(?:do|does|did|is|are|was|were|can|could|would|should|will|have|has) not\b|"
                                r"\b(?:it|that|there|what) is\b|\b(?:you|we|they) are\b|\bI am\b|\b(?:you|we|they|I) will\b", text, re.I))
    window = low[:300]
    mattr = (statistics.mean(len(set(window[i:i + 50])) / 50 for i in range(0, len(window) - 49, 10))
             if len(window) >= 50 else 0.75)
    ns = max(len(sents), 1)
    f = {
        "lex_weight": per100(sum(lex_hits)),
        "lex_hits": per100(len(lex_hits)),
        "tell_phrases": per100(len(TELL_PHRASES.findall(text))),
        "em_dash": per100(text.count("—") + text.count(" -- ")),
        "semicolon": per100(text.count(";")),
        "colon": per100(text.count(":")),
        "comma": per100(text.count(",")),
        "question": per100(text.count("?")),
        "exclaim": per100(text.count("!")),
        "paren": per100(text.count("(")),
        "quote": per100(len(re.findall(r"[\"“”]", text))),
        "contraction_rate": contractions / max(contractions + expandable, 1),
        "contractions": per100(contractions),
        "sent_mean": mean,
        "sent_sd": sd,
        "sent_cv": sd / mean if mean else 0,
        "sent_short": sum(l < 8 for l in L) / len(L),
        "sent_long": sum(l > 30 for l in L) / len(L),
        "word_len": statistics.mean(len(t) for t in low) if low else 0,
        "long_words": sum(len(t) >= 10 for t in low) / n,
        "mattr": mattr,
        "ai_openers": sum(bool(OPENERS_AI.match(s)) for s in sents) / ns,
        "this_openers": sum(bool(re.match(r"^(?:This|These)\b", s)) for s in sents) / ns,
        "conj_openers": sum(bool(re.match(r"^(?:And|But|So|Or)\b", s)) for s in sents) / ns,
        "ing_tails": per100(len(re.findall(r",\s+\w+ing\b[^,.;!?]{0,80}[.!?]", text))),
        "triplets": per100(len(re.findall(r"\b\w+(?: \w+)?, \w+(?: \w+)?,? and \w+", text))),
    }
    for w in FUNCTION_WORDS:
        f["fw_" + w] = per100(low.count(w))
    return f


def detector_prob(text):
    """P(AI) from the trained logistic-regression detector in data/detector.json."""
    if not DETECTOR:
        return None
    f = features(text)
    z = DETECTOR["intercept"]
    for name, mu, sd, w in zip(DETECTOR["features"], DETECTOR["mean"], DETECTOR["std"], DETECTOR["coef"]):
        z += w * ((f.get(name, 0.0) - mu) / (sd or 1.0))
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


def score(text):
    f = features(text)
    prob = detector_prob(text)
    if prob is None:  # heuristic fallback when the detector file is missing
        pts = (min(35, f["lex_weight"] * 4) + min(15, f["em_dash"] * 3) + 20 * max(0, 1 - f["sent_cv"] / 0.6)
               + 15 * (1 - f["contraction_rate"]) + (10 if f["sent_mean"] > 22 else 5 if f["sent_mean"] > 17 else 0))
        prob = min(1.0, pts / 100)
    toks = re.findall(r"[A-Za-z][a-z'’]*", text)
    return {
        "ai_score": round(100 * prob),
        "words": len(toks),
        "ai_words": sum(1 for t in toks if LEXICON.get(t.lower(), 0) >= 1.0),
        "tell_phrases": len(TELL_PHRASES.findall(text)),
        "em_dashes": text.count("—") + text.count(" -- "),
        "avg_sentence_len": round(f["sent_mean"], 1),
        "burstiness": round(f["sent_cv"], 2),
        "contraction_rate": round(f["contraction_rate"], 2),
        "questions": text.count("?"),
    }


def sentence_ai_scores(text):
    """Rank sentences by AI-vocabulary weight per word (for --explain)."""
    out = []
    for s in split_sentences_plain(text):
        toks = [t.lower() for t in re.findall(r"[A-Za-z][a-z'’]*", s)]
        if toks:
            w = (sum(LEXICON.get(t, 0) for t in toks) + 2 * len(TELL_PHRASES.findall(s))
                 + (1.5 if OPENERS_AI.match(s) else 0) + s.count("—"))
            out.append((w / len(toks) * 10, s))
    return sorted(out, reverse=True)


# ---------------------------------------------------------------------------
# The rewriter. Regexes compile once per process.
# ---------------------------------------------------------------------------
_DELETE_RX = [re.compile(r"(?<![\w-])" + p, re.I) for p in DELETE_PATTERNS]
_STRUCT_RX = [(re.compile(p, re.I), r) for p, r in STRUCTURES]
_VERB_RX = []
for _forms, _repls, _after in VERBS.values():
    for _i, _form in enumerate(_forms):
        if _i == 3 and _forms[3] == _forms[2]:
            continue  # same spelling as the past tense: handled at _i == 2 with a participle check
        _VERB_RX.append((re.compile(r"\b" + _form + r"\b" + (f"(?={_after})" if _after else ""), re.I), _i, _repls))
_PHRASE_RX = [(re.compile(r"\b" + p + ("" if p.endswith((")", " ")) else r"\b"), re.I), r) for p, r in PHRASES]
_TRANS_RX = [(re.compile(p), o) for p, o in TRANSITIONS]


class Humanizer:
    def __init__(self, text, seed=0, intensity=1.0, contraction_rate=0.92):
        self.text = text
        self.apos = "’" if text.count("’") > text.count("'") else "'"
        self.rng = random.Random(seed)
        self.contraction_rate = contraction_rate
        # intensity 0 (the default) adds no lines of its own: only opt-in via --intensity.
        self.inject_budget = 0 if intensity <= 0 else max(1, int(len(text.split()) / 120 * intensity))
        self.fragment_budget = 0 if intensity <= 0 else (1 if intensity < 1.5 else 2)
        self.used, self.picked, self.log = set(), set(), []
        self.reverts = 0
        self.body = re.sub(r"^\s*#.*$", "", text, flags=re.M)

    def pick(self, options):
        if isinstance(options, str):
            return options
        fresh = [o for o in options if o not in self.picked] or list(options)
        c = self.rng.choice(fresh)
        self.picked.add(c)
        return c

    def a(self, s):
        return s.replace("'", self.apos)

    def lower_first_word(self, s):
        m = re.match(r"(\W*)([A-Za-z][\w'’-]*)(.*)", s, re.S)
        if not m:
            return s
        pre, w, rest = m.groups()
        if w == "I" or re.match(r"I['’]", w) or sum(c.isupper() for c in w) > 1:
            return s
        low = w.lower()
        if low in COMMON_STARTS:
            return pre + low + rest
        if re.search(r"[a-z,;:][ \t]+" + re.escape(w) + r"\b", self.body):  # capitalized mid-sentence: a name
            return s
        return pre + low + rest

    # ---- transforms --------------------------------------------------------
    def delete_filler(self, s):
        for rx in _DELETE_RX:
            s, n = rx.subn("", s)
            if n:
                self.log.append("cut filler: " + rx.pattern[11:50])
        return s

    def structures(self, s):
        for rx, r in _STRUCT_RX:
            new = rx.sub(r, s)
            if new != s:
                self.log.append("structure: " + rx.pattern[:45])
                s = new
        return s

    def swap_verbs(self, s):
        for rx, i, repls in _VERB_RX:
            def repl(m, i=i, repls=repls, cur=s):
                rep = repls[3] if i == 2 and PARTICIPLE_CUE.search(cur[:m.start()]) else repls[i]
                if "{who}" in rep:
                    rep = rep.format(who=m.group("who"))
                self.log.append(f"swap: {m.group(0)} -> {rep}")
                return match_case(m.group(0), rep)
            s = rx.sub(repl, s)
        return s

    def swap_phrases(self, s):
        for rx, r in _PHRASE_RX:
            def repl(m, r=r):
                if callable(r):
                    new = r(m)
                elif isinstance(r, str) and "\\" in r:
                    new = m.expand(r)
                else:
                    new = self.a(self.pick(r))
                self.log.append(f"swap: {m.group(0)} -> {new}")
                return match_case(m.group(0), new)
            s = rx.sub(repl, s)
        return s

    def contractions(self, s):
        A = self.apos
        nb = r"(?!\s*[.,;:!?)\"”—-])"
        p = lambda: self.rng.random() < self.contraction_rate

        def neg(m):
            w = m.group(1)
            if not p():
                return m.group(0)
            low = w.lower()
            if low == "will":
                return match_case(w, "won" + A + "t")
            if low in ("can", "cannot"):
                return match_case(w, "can" + A + "t")
            return w + "n" + A + "t"
        s = re.sub(r"\b(cannot)\b" + nb, neg, s, flags=re.I)
        s = re.sub(r"\b(do|does|did|is|are|was|were|could|should|would|has|have|had|will|can) not\b(?! only\b)" + nb, neg, s, flags=re.I)
        s = re.sub(r"\b(it|that|there|here|what|who|he|she|everyone|nobody) is\b(?! not\b)" + nb,
                   lambda m: m.group(1) + A + "s" if p() else m.group(0), s, flags=re.I)
        s = re.sub(r"\b(you|we|they) are\b(?! not\b)" + nb, lambda m: m.group(1) + A + "re" if p() else m.group(0), s, flags=re.I)
        s = re.sub(r"\bI am\b" + nb, "I" + A + "m", s)
        s = re.sub(r"\b(you|we|they|I) will\b" + nb, lambda m: m.group(1) + A + "ll" if p() else m.group(0), s, flags=re.I)
        s = re.sub(r"\b(it|that) will\b" + nb, lambda m: m.group(1) + A + "ll" if self.rng.random() < 0.5 else m.group(0), s, flags=re.I)
        s = re.sub(r"\b(I|you|we|they) have (been|got|seen|done|learned|built|made|found|covered|heard|tried|probably|already|never|shown)\b",
                   lambda m: m.group(1) + A + "ve " + m.group(2), s, flags=re.I)
        s = re.sub(r"\bLet us (look|dive|explore|take|start|talk|break|get|walk|dig|begin)\b", "Let" + A + "s \\1", s)
        return s

    def fix_dashes(self, s):
        s = re.sub(r"\s+--\s+", " — ", s)
        s = re.sub(r"(?<=[\w%)])\s*[—–]\s*(?=[\w(])", " — ", s)
        parts = s.split(" — ")
        if len(parts) == 1:
            return s
        self.log.append(f"em dash x{len(parts) - 1}")
        if len(parts) == 3:
            mid = parts[1]
            tail = parts[2]
            sep = ", " if re.match(r"\w+ing\b|which\b|so\b|and\b|but\b", tail) else " "
            return (parts[0] + " (" + mid + ")" + sep + tail) if len(mid.split()) <= 6 else (parts[0] + ", " + mid + ", " + tail)
        out = parts[0]
        for nxt in parts[1:]:
            w = nxt.split()
            first = re.split(r"['’]", w[0].lower())[0] if w else ""
            if len(w) >= 4 and first in PRONOUN_SUBJECTS and not out.rstrip().endswith(","):
                out = out.rstrip() + ". " + cap_first(nxt)
            elif len(w) <= 6:
                out = out.rstrip() + ", " + nxt
            else:
                out = out.rstrip() + ", " + nxt
        return out

    def fix_colon_clause(self, s):
        m = re.match(r"^(.{20,}?[a-z)]): ((?:it|this|that|they|we|you|I|the|most|many|some|our|your|their|there|he|she) \w+(?: \S+){3,})$", s)
        if m and m.group(1).count("(") == m.group(1).count(")") and not re.search(r"\b(?:following|these|three|two|four|five|steps?|reasons?|ways?):$", m.group(1) + ":"):
            self.log.append("colon -> two sentences")
            return [m.group(1) + ".", cap_first(m.group(2))]
        return [s]

    def fix_semicolons(self, s):
        if ";" not in s or "&" in s:
            return [s]
        left, right = s.split(";", 1)
        rw = right.split()
        pronoun_start = bool(rw) and re.split(r"['’]", rw[0].lower())[0] in PRONOUN_SUBJECTS
        if len(left.split()) >= 4 and (len(rw) >= 4 or (pronoun_start and len(rw) >= 2)):
            self.log.append("semicolon split")
            return [left.strip() + ".", cap_first(right.strip())]
        return [s]

    def split_long(self, s):
        if len(s.split()) < 32:
            return [s]
        for joiner, start in ((", which means ", "That means "), (", which is why ", "That's why "), (", but ", "But ")):
            idx = s.find(joiner)
            while idx != -1:
                left, right = s[:idx], s[idx + len(joiner):]
                rw = right.split()
                ok = joiner.startswith(", which") or (rw and rw[0].lower().strip("’'") in SUBJECT_WORDS)
                if len(left.split()) >= 8 and len(rw) >= 6 and ok and left.count("(") == left.count(")"):
                    self.log.append(f"split long sentence at '{joiner.strip()}'")
                    return [left.strip() + ".", self.a(start) + right.strip()]
                idx = s.find(joiner, idx + 1)
        return [s]

    def transition(self, s):
        for rx, opts in _TRANS_RX:
            m = rx.match(s)
            if not m:
                continue
            choices = opts if self.fragment_budget > 0 else [o for o in opts if not o.rstrip().endswith("?")]
            c = self.a(self.pick(choices or ["So, "]))
            if c.rstrip().endswith("?"):
                self.fragment_budget -= 1
            rest = s[m.end():]
            rest = cap_first(rest) if c.endswith("? ") else self.lower_first_word(rest)
            self.log.append(f"transition: {m.group(0).strip()} -> {c.strip()}")
            return c + rest
        return s

    # ---- guard --------------------------------------------------------------
    @staticmethod
    def guard(old, new, heading=False):
        """Reason string if `new` breaks meaning or grammar relative to `old`, else None."""
        if not new.strip():
            return "empty"
        nums = lambda t: sorted(re.findall(r"\d[\d,.]*\d%?|\d%?", t))
        if nums(old) != nums(new):
            return "numbers changed"
        if old.count(PH_OPEN) != new.count(PH_OPEN):
            return "protected text lost"
        old_neg = re.sub(r"\bnot (?:only|just)\b(?=[^.!?]*\bbut also\b)", "", old, flags=re.I)
        if len(NEGATION.findall(old_neg)) > len(NEGATION.findall(new)):
            return "negation lost"
        names_old = set() if heading else set(re.findall(r"(?<=[a-z,;:] )[A-Z][\w-]+", old))
        if not names_old <= set(re.findall(r"[A-Z][\w-]+", new)):
            return "name lost"
        for o, c in (("(", ")"), ("[", "]"), ("“", "”")):
            if new.count(o) - new.count(c) != old.count(o) - old.count(c):
                return "unbalanced brackets"
        if new.count('"') % 2 != old.count('"') % 2:
            return "unbalanced quotes"
        dbl = re.compile(r"\b(\w+) \1\b", re.I)
        if dbl.search(new) and not dbl.search(old):
            return "doubled word"
        low_start = re.compile(r"(?:^|[.!?]\s+)[a-z]")
        if low_start.search(new) and not low_start.search(old):
            return "lowercase sentence start"
        broken = re.compile(r"[,:;]\s*[.!?]|\s[,.;:](?!\d)|^[,.;:]|,,|\.\.(?!\.)")
        if broken.search(new) and not broken.search(old):
            return "broken punctuation"
        agree = re.search(r"\b(?:they|we|you|I|these \w+s|those \w+s|teams|companies|tools|users|people|leaders|marketers) "
                          r"(?:lets|helps|shows|builds|improves|makes sure|uses|changes|supports|starts|boosts|cuts|covers|handles|reduces|gives|matters|proves)\b", new)
        if agree and agree.group(0) not in old:
            return "agreement"
        agree = re.search(r"\b(?:it|this|that|he|she) (?:matter|prove|be a big part)\b", new)
        if agree and agree.group(0) not in old:
            return "agreement"
        return None

    def safe_rewrite(self, sent):
        """Apply transforms in stages; keep the most-changed version that passes the guard."""
        if EMPTY_SENTENCES.match(sent.strip()):
            self.log.append(f"cut empty sentence: {sent.strip()}")
            return []
        stages = [
            lambda s: self.contractions(self.swap_phrases(self.swap_verbs(self.structures(self.delete_filler(s))))),
            lambda s: self.contractions(self.swap_phrases(self.swap_verbs(self.delete_filler(s)))),
            lambda s: self.contractions(self.swap_verbs(s)),
            lambda s: self.contractions(s),
        ]
        for i, stage in enumerate(stages):
            mark = len(self.log)
            new = cap_first(re.sub(r"\s{2,}", " ", stage(sent)).strip())
            new = re.sub(r"\s+([,.;:!?])", r"\1", new)
            new = self.fix_dashes(new)
            pieces = []
            for part in self.fix_semicolons(new):
                for part2 in self.fix_colon_clause(part):
                    pieces.extend(self.split_long(part2))
            pieces = [cap_first(p) for p in pieces]
            why = self.guard(sent, " ".join(pieces))
            if why is None:
                return pieces
            self.reverts += 1
            del self.log[mark:]
            self.log.append(f"guard [{why}] -> safer pass {i + 2}: {sent[:60]}...")
        return [sent]

    # ---- human touches ------------------------------------------------------
    def can_inject(self, kind):
        return self.inject_budget > 0 and kind not in self.used

    def spend(self, kind, note):
        self.inject_budget -= 1
        self.used.add(kind)
        self.log.append(f"human touch [{kind}]: {note}")

    def inject_human(self, sents):
        out = []
        for i, s in enumerate(sents):
            m = re.match(r"^([A-Z][\w\s,'’-]{2,50}?) (is|are) (?:so |very |really |especially )?(?:important|essential|crucial|critical|vital|key) because (.+)$", s)
            if m and self.can_inject("why"):
                verb = "does" if m.group(2) == "is" else "do"
                out.append(self.a(f"Why {verb} {self.lower_first_word(m.group(1))} matter? Because {m.group(3)}"))
                self.spend("why", "rhetorical question")
                continue
            m = re.match(r"^(?:But|However,|That said,) (.+)$", s)
            if m and i > 0 and len(s.split()) > 8 and self.can_inject("catch") and self.rng.random() < 0.5:
                out.append(self.a("Here's the catch: ") + self.lower_first_word(m.group(1)))
                self.spend("catch", "contrast opener")
                continue
            out.append(s)
            nxt = sents[i + 1] if i + 1 < len(sents) else ""
            if (re.search(r"\b(?:many|most|a lot of|plenty of|too many)\b.{0,40}\b(?:struggle|struggling|fail|failing|waste|wasting|lose|losing|"
                          r"spend hours|get stuck|miss|drown|juggle)\b", s, re.I) and self.can_inject("familiar") and not s.endswith("?")):
                out.append(self.pick(STRUGGLE_REACTIONS))
                self.spend("familiar", "reader check-in")
            elif (re.search(r"\b\d{2,3}(?:\.\d+)?\s?%|\b\d+(?:\.\d+)?x\b|\b\d+ times\b", s) and self.can_inject("stat")
                  and nxt and not re.match(r"^(?:That|This|Let|Think|It)\b", nxt)):
                comparative = re.search(r"\b(?:higher|lower|more|less|faster|slower|than|vs\.?|compared|times|x)\b", s)
                options = STAT_REACTIONS if comparative else [o for o in STAT_REACTIONS if "gap" not in o]
                out.append(self.a(self.pick(options)))
                self.spend("stat", "reaction to a number")
        return out

    # ---- structure ----------------------------------------------------------
    @staticmethod
    def split_sentences(para):
        protected = para
        for i, ab in enumerate(ABBREVIATIONS):
            protected = protected.replace(ab, f"§{i}§")
        parts = re.split(r"(?:(?<=[.!?])|(?<=[.!?][\"”’)]))\s+(?=[\"“(]?[A-Z0-9" + PH_OPEN + r"])", protected)
        res = []
        for p in parts:
            for i, ab in enumerate(ABBREVIATIONS):
                p = p.replace(f"§{i}§", ab)
            if p.strip():
                res.append(p.strip())
        return res

    def regroup(self, sents):
        """Break long paragraphs into 1-3 sentence chunks so the page rhythm varies."""
        if len(sents) <= 3:
            return [sents]
        paras, cur = [], []
        target = self.rng.choice([2, 3, 3])
        for s in sents:
            cur.append(s)
            if len(cur) >= target:
                paras.append(cur)
                cur = []
                target = self.rng.choice([1, 2, 3, 3]) if len(s.split()) > 6 else self.rng.choice([2, 3])
        if cur:
            if len(cur) == 1 and paras and len(cur[0].split()) > 12:
                paras[-1].extend(cur)
            else:
                paras.append(cur)
        self.log.append(f"split paragraph of {len(sents)} sentences into {len(paras)}")
        return paras

    def process_prose(self, para):
        sents = []
        for s in self.split_sentences(para):
            sents.extend(self.safe_rewrite(s))
        if not sents:
            return ""
        out = []
        for s in sents:
            t = self.transition(s)
            out.append(t if self.guard(s, t) is None else s)
        out = self.inject_human(out)
        return " ".join(out)

    def process_line_light(self, line):
        """Headings, list items, quotes: vocabulary + contractions only."""
        m = re.match(r"^(\s*(?:#{1,6}\s+|[-*+]\s+|\d+[.)]\s+|>\s*)?)(.*)$", line)
        prefix, body = m.groups()
        if not body.strip():
            return line
        new = self.swap_phrases(self.swap_verbs(self.delete_filler(body)))
        if not prefix.strip().startswith("#"):
            new = self.fix_dashes(self.contractions(new))
        new = cap_first(re.sub(r"\s{2,}", " ", new).strip())
        if prefix.strip().startswith("#") and new != body:
            new = title_case_like(body, new)
        if self.guard(body, new, heading=prefix.strip().startswith("#")):
            self.reverts += 1
            new = body
        return prefix + new

    def run(self):
        text, store = protect(self.text)
        blocks = re.split(r"\n\s*\n", text.strip())
        out, in_code = [], False
        for block in blocks:
            if in_code or block.lstrip().startswith("```"):
                out.append(block)
                if block.count("```") % 2 == 1:
                    in_code = not in_code
                continue
            lines = logical_lines(block.split("\n"))
            if any(l.strip().startswith("|") for l in lines):  # tables stay as they are
                out.append("\n".join(l if l.strip().startswith("|") else self.process_line_light(l) for l in lines))
                continue
            # Every line is its own unit: headings, list items and paragraphs keep their own line.
            done = []
            for l in lines:
                if STRUCT_LINE.match(l) or is_heading_like(l):
                    done.append(self.process_line_light(l))
                else:
                    done.append(self.process_prose(l.strip()))
            out.append("\n".join(x for x in done if x.strip()))
        return restore(cleanup("\n\n".join(x for x in out if x.strip())), store) + "\n"


STRUCT_LINE = re.compile(r"^\s*(#{1,6}\s|[-*+]\s|\d+[.)]\s|>)")


def is_heading_like(line):
    """A short line with no closing punctuation: a heading pasted without # marks."""
    t = line.strip().strip("*_")
    return 0 < len(t.split()) <= 14 and not re.search(r"[.!?:;,]$", t)


def logical_lines(lines):
    """Rejoin hard-wrapped lines (a line without closing punctuation followed by a lowercase start);
    every other line break is the author's and is kept."""
    res = []
    for l in lines:
        t = l.strip()
        if not t:
            continue
        if (res and not STRUCT_LINE.match(l) and re.match(r"^[a-z(]", t)
                and not re.search(r"[.!?:;\"”)*_]$", res[-1].strip())):
            res[-1] = res[-1].rstrip() + " " + t
        else:
            res.append(l.rstrip())
    return res


def cleanup(text):
    parts = re.split(r"(```.*?```)", text, flags=re.S)
    return "".join(p if p.startswith("```") else _cleanup(p) for p in parts).strip()


def _cleanup(s):
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"\b((?i:help|helps|helping|helped|let|lets|letting)) ((?i:you|them|us|teams|users|people|customers|reps|leaders|sellers|marketers|managers|employees)) to\b", r"\1 \2", s)
    s = re.sub(r"\b(Help|Helps|Let|Lets) (Teams|Users|People|Customers|Reps|Leaders|Sellers|Marketers|Managers|You) To\b", r"\1 \2", s)
    s = re.sub(r"\b(is|are|was|were)n(['’])t only\b", r"\1n\2t just", s)
    s = re.sub(r"\b(make|makes|made|making) sure that\b", r"\1 sure", s)
    s = re.sub(r" +([,.;:!?])", r"\1", s)
    s = re.sub(r",\s*,", ",", s)
    s = re.sub(r"\.\s*\.(?!\.)", ".", s)
    s = re.sub(r"\(\s+", "(", s)
    s = re.sub(r"\s+\)", ")", s)
    s = re.sub(r"\b([Aa]) (?=[aeiouAEIOU]\w)(?!(?:one|use[sdr]?|user|usual|unique|uni\w*|euro\w*|once|U\w*)\b)", lambda m: m.group(1) + "n ", s)
    s = re.sub(r"\b([Aa])n (?=[b-df-hj-np-tv-zB-DF-HJ-NP-TV-Z])(?!(?:hour|honest|honor|heir|SEO|SaaS|MBA|FAQ|SMS|HR|MQL|SQL|SDR|NPS|LLM|API|SLA|RFP|FBI|MVP|NFT|R&D)\b)",
               lambda m: m.group(1) + " ", s)
    return s


# ---------------------------------------------------------------------------
# Variant search: build N versions, keep the one that reads most human
# ---------------------------------------------------------------------------
def humanize(text, variants=8, seed=None, intensity=0.0):
    base = int(hashlib.md5(text.encode()).hexdigest()[:8], 16) if seed is None else seed
    best = None
    for k in range(max(1, variants)):
        h = Humanizer(text, seed=base + k * 7919, intensity=intensity)
        out = h.run()
        prob = detector_prob(out)
        cost = (prob if prob is not None else score(out)["ai_score"] / 100) + 0.01 * h.reverts
        if best is None or cost < best[0]:
            best = (cost, out, h, k)
    return best[1], best[2], best[3]


def report(before, after, variant=None, variants=None, reverts=0):
    rows = [("AI-likeness (detector, lower=better)", "ai_score"), ("AI-overused words", "ai_words"),
            ("AI tell phrases", "tell_phrases"), ("Em dashes", "em_dashes"), ("Avg sentence length", "avg_sentence_len"),
            ("Burstiness (higher=more human)", "burstiness"), ("Contraction rate", "contraction_rate"),
            ("Questions", "questions"), ("Words", "words")]
    lines = ["", "=== Humanizer report ===", f"{'metric':38} {'before':>8} {'after':>8}"]
    for label, k in rows:
        lines.append(f"{label:38} {before[k]!s:>8} {after[k]!s:>8}")
    if variants:
        lines.append(f"Picked variant {variant + 1} of {variants}. Sentences the guard sent to a safer pass: {reverts}.")
    if not DETECTOR:
        lines.append("(data/detector.json missing: AI-likeness is a heuristic)")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Humanize AI-written blog text.")
    ap.add_argument("input", help="input file, or - for stdin")
    ap.add_argument("-o", "--output", help="output file (default <input>.humanized.md; '-' for stdout)")
    ap.add_argument("--variants", type=int, default=8, help="how many versions to try (default 8)")
    ap.add_argument("--seed", type=int, help="fix the starting seed for a reproducible run")
    ap.add_argument("--intensity", type=float, default=None,
                    help="0 (default) adds no lines of its own; 0.5-1.6 adds a few reader check-ins and reactions")
    ap.add_argument("--rewrite", action="store_true",
                    help="first rewrite the structure with Claude (needs `pip install anthropic` and `ant auth login` "
                         "or ANTHROPIC_API_KEY), then run the rules and check every fact survived")
    ap.add_argument("--passes", type=int, default=2, help="with --rewrite: max Claude passes (default 2)")
    ap.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh", "max"],
                    help="with --rewrite: how hard Claude works (default high)")
    ap.add_argument("--score-only", action="store_true", help="only print the AI-likeness report")
    ap.add_argument("--explain", action="store_true", help="list the most AI-sounding sentences of the input")
    ap.add_argument("--log", action="store_true", help="print every change made")
    args = ap.parse_args()

    text = sys.stdin.read() if args.input == "-" else open(args.input, encoding="utf-8").read()
    before = score(text)
    if args.explain:
        print("Most AI-sounding sentences (AI-vocabulary weight per 10 words):", file=sys.stderr)
        for w, s in sentence_ai_scores(text)[:8]:
            print(f"  {w:5.1f}  {s[:110]}", file=sys.stderr)
    if args.score_only:
        print(report(before, before), file=sys.stderr)
        return
    source, lost = text, []
    if args.rewrite:
        from rewrite import rewrite, missing_facts
        print("Rewriting with Claude...", file=sys.stderr)
        source, _ = rewrite(text, passes=args.passes, effort=args.effort,
                            log=lambda m: print("  " + m, file=sys.stderr))
    # After a Claude rewrite the voice is already human: the rules only clean up, no stock lines.
    intensity = args.intensity if args.intensity is not None else 0.0
    result, h, k = humanize(source, variants=args.variants, seed=args.seed, intensity=intensity)
    if args.rewrite:
        lost = missing_facts(text, result)
    after = score(result)
    if args.output == "-" or (args.input == "-" and not args.output):
        sys.stdout.write(result)
    else:
        path = args.output or re.sub(r"(\.\w+)?$", r".humanized.md", args.input, count=1)
        with open(path, "w", encoding="utf-8") as f:
            f.write(result)
        print(f"Saved: {path}", file=sys.stderr)
    if args.log:
        print("\n".join("  - " + l for l in h.log), file=sys.stderr)
    print(report(before, after, k, args.variants, h.reverts), file=sys.stderr)
    if lost:
        print("\nCHECK THESE: in the draft but not in the result (put them back if they matter):", file=sys.stderr)
        for x in lost:
            print("  - " + x, file=sys.stderr)


if __name__ == "__main__":
    main()
