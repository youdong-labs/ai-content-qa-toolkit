#!/usr/bin/env python3
"""deai_check - rule-based detector for AI-flavoured Chinese writing.

Scans JSON content files (event tables, dialogue, item descriptions, ...)
for the fingerprints of unedited LLM output:

- HARD  stock "style" phrases and user-supplied banned words -> exit 1
- FLAG  common AI tells, repeated openings, near-duplicate bodies
        -> listed for human review, exit stays 0

Usage:
    python3 deai_check.py <content.json> [--banned banned_words.txt]
                          [--report report.json]

The input JSON may be a list, or an object containing a list under one of
the keys "events" / "items" / "entries". Each entry is expected to carry
text in fields such as title/body/name/desc and options[].text/result -
adjust TEXT_FIELDS if your format differs.
"""
import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

VERSION = "1.0.0"

# Stock phrases that almost always mean unedited model output (hard fail).
STYLE = ["命运的齿轮", "不禁", "油然而生", "心中暗道", "嘴角微微上扬",
         "深邃的眼眸", "仿佛在诉说", "岁月静好", "值得一提的是",
         "综上所述", "总而言之", "在当今社会", "随着科技的发展",
         "旨在", "赋能", "一站式", "显著提升", "高效便捷"]

# Common AI tells (warn level: listed for human review, not an auto-fail).
AI_TELLS = ["不由得", "忍不住", "一时间", "刹那间", "恍惚间", "心头一暖",
            "在这一刻", "这一刻", "缓缓地", "轻轻地", "悄悄地", "突然间",
            "竟然", "没想到", "谁知", "原来", "仿佛", "宛如", "如同",
            "好似", "不由自主", "情不自禁", "下意识地", "嘴角", "眼眸",
            "眸子", "深邃", "清澈", "淡淡的", "一抹", "一丝", "一缕",
            "心中", "心头", "脑海", "思绪万千", "命运", "缘分", "宿命",
            "注定", "命中注定", "天意"]

TEXT_FIELDS = ("title", "body", "name", "desc", "verdict", "note")
OPTION_FIELDS = ("text", "result")


def texts_of(entry):
    """Yield (field, text) for every checkable text in one entry."""
    out = []
    for key in TEXT_FIELDS:
        if isinstance(entry.get(key), str) and entry[key]:
            out.append((key, entry[key]))
    options = entry.get("options")
    if isinstance(options, list):
        for opt in options:
            if isinstance(opt, dict):
                for key in OPTION_FIELDS:
                    if isinstance(opt.get(key), str) and opt[key]:
                        out.append(("opt_" + key, opt[key]))
    return out


def read_word_file(path):
    lines = Path(path).read_text(encoding="utf-8-sig").splitlines()
    words = [w for line in lines if (w := line.strip()) and not w.startswith("#")]
    if not words:
        raise ValueError(f"banned word file {path} has no valid entries")
    return words


def wordlist_metadata(banned):
    rules = json.dumps({"STYLE": STYLE, "BANNED": list(banned)},
                       ensure_ascii=False)
    return {"version": VERSION,
            "sha256": hashlib.sha256(rules.encode("utf-8")).hexdigest()}


def load_entries(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data, "entries"
    for key in ("events", "items", "entries"):
        if isinstance(data.get(key), list):
            return data[key], key
    raise ValueError("input must be a JSON list or contain an "
                     "'events'/'items'/'entries' list")


def scan(entries, banned):
    hard, flags, bodies = [], [], []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        eid = entry.get("id", "?")
        for field, text in texts_of(entry):
            for word in STYLE:
                if word in text:
                    hard.append(f"{eid} [{field}] STYLE:{word}")
            for word in banned:
                if word in text:
                    hard.append(f"{eid} [{field}] BANNED:{word}")
            for word in AI_TELLS:
                if word in text:
                    flags.append(f"{eid} [{field}] AI_TELL:{word}")
        if isinstance(entry.get("body"), str) and entry["body"]:
            bodies.append((eid, entry["body"]))
    # Repeated openings: same first 4 chars in >= 5 bodies.
    opens = Counter(b[:4] for _, b in bodies if len(b) >= 4)
    for prefix, n in opens.most_common():
        if n >= 5:
            flags.append(f"OPEN_REPEAT:{prefix} x{n}")
    # Near-duplicate bodies: 4-gram Jaccard similarity > 0.6.
    def grams(s):
        return {s[i:i + 4] for i in range(len(s) - 3)} if len(s) >= 4 else set()
    g = [(i, grams(b)) for i, b in bodies]
    for a in range(len(g)):
        for b in range(a + 1, len(g)):
            ga, gb = g[a][1], g[b][1]
            if ga and gb:
                sim = len(ga & gb) / len(ga | gb)
                if sim > 0.6:
                    flags.append(f"NEAR_DUP:{g[a][0]} ~ {g[b][0]} sim={sim:.2f}")
    return hard, flags


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--banned", type=Path,
                        help="extra banned words, one per line (# = comment)")
    parser.add_argument("--report", type=Path, help="write a JSON report")
    args = parser.parse_args()
    try:
        banned = tuple(read_word_file(args.banned)) if args.banned else ()
        entries, key = load_entries(args.input)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR {exc}")
        return 2
    hard, flags = scan(entries, banned)
    meta = wordlist_metadata(banned)
    if args.report:
        args.report.write_text(json.dumps(
            {"checked": len(entries), "HARD": hard, "FLAG": flags,
             "wordlist": meta}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
    print(f"checked {len(entries)} {key} from {args.input.name}")
    print(f"wordlist_version={meta['version']} sha256={meta['sha256'][:16]}...")
    print(f"HARD: {len(hard)}  FLAG: {len(flags)}")
    for level, msg in [("HARD", h) for h in hard] + [("FLAG", f) for f in flags[:80]]:
        print(" ", level, msg)
    return 1 if hard else 0


if __name__ == "__main__":
    sys.exit(main())
