#!/usr/bin/env python3
"""validate_events - structural validator for narrative event tables.

Built for text games / interactive fiction pipelines where hundreds of
LLM-generated events must pass a build-time gate before they enter a game:
field schema, text length windows, attribute/stage/category vocabularies,
flag vocabulary, id uniqueness, predecessor-chain integrity and a
per-stage "fallback" quota (enough unconditional events that the runtime
pool can never run dry).

Everything project-specific lives in a JSON config - see
examples/validator_config.json. The event format:

    {"id": 101, "title": "...", "body": "...", "stage": "early",
     "category": "encounter", "once": false, "cooldown": 0,
     "cond": "", "cond_prev": null, "effects": {"funds": -20},
     "flags_add": ["met_trader"],
     "options": [{"text": "...", "result": "...",
                  "effects": {"morale": 5}, "flags_add": []}]}

Usage:
    python3 validate_events.py <events.json> --config validator_config.json
                               [--report report.json]
Exit code 0 = clean, 1 = errors found, 2 = could not run.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

BASE_FIELDS = {"id", "title", "body", "stage", "category", "once",
               "cooldown", "cond", "cond_prev", "effects", "flags_add",
               "options"}
OPTION_FIELDS = {"text", "result", "effects", "flags_add"}


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


class Report:
    def __init__(self):
        self.errors = []
        self.warnings = []

    def error(self, where, msg):
        self.errors.append(f"{where}: {msg}")

    def warn(self, where, msg):
        self.warnings.append(f"{where}: {msg}")


def check_text(rep, where, value, window, field):
    lo, hi = window
    if not isinstance(value, str) or not value.strip():
        rep.error(where, f"{field} must be non-empty text")
    elif not lo <= len(value) <= hi:
        rep.error(where, f"{field} is {len(value)} chars (must be {lo}-{hi})")


def check_effects(rep, where, effects, attrs):
    if effects is None:
        return
    if not isinstance(effects, dict):
        rep.error(where, "effects must be an object")
        return
    for key, val in effects.items():
        if attrs and key not in attrs:
            rep.error(where, f"unknown attribute '{key}'")
        if not isinstance(val, (int, float)) or isinstance(val, bool):
            rep.error(where, f"effect '{key}' must be a number")


def check_flags(rep, where, flags, vocab):
    if flags is None:
        return
    if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags):
        rep.error(where, "flags_add must be a list of strings")
        return
    for f in flags:
        if vocab and f not in vocab:
            rep.error(where, f"flag '{f}' not in vocabulary")


def validate(events, cfg):
    rep = Report()
    attrs = set(cfg.get("attrs", []))
    stages = cfg.get("stages", [])
    categories = set(cfg.get("categories", []))
    vocab = set(cfg.get("flags", []))
    body_win = cfg.get("body_len", [40, 90])
    title_win = cfg.get("title_len", [2, 20])
    result_win = cfg.get("option_result_len", [10, 20])
    allowed = BASE_FIELDS | set(cfg.get("extra_fields", []))

    ids = Counter()
    by_id = {}
    for e in events:
        if isinstance(e, dict) and "id" in e:
            ids[e["id"]] += 1
            by_id.setdefault(e["id"], e)
    for eid, n in ids.items():
        if n > 1:
            rep.error(f"event {eid}", f"duplicate id x{n}")

    fallback = Counter()
    for e in events:
        if not isinstance(e, dict):
            rep.error("events", "each event must be an object")
            continue
        eid = e.get("id", "?")
        where = f"event {eid}"
        for key in e.keys() - allowed:
            rep.error(where, f"unknown field '{key}'")
        check_text(rep, where, e.get("title"), title_win, "title")
        check_text(rep, where, e.get("body"), body_win, "body")
        if stages and e.get("stage") not in stages:
            rep.error(where, f"stage '{e.get('stage')}' not in {stages}")
        if categories and e.get("category") not in categories:
            rep.error(where, f"category '{e.get('category')}' not allowed")
        check_effects(rep, where, e.get("effects"), attrs)
        check_flags(rep, where, e.get("flags_add"), vocab)
        prev = e.get("cond_prev")
        if prev is not None and prev not in by_id:
            rep.error(where, f"cond_prev {prev} does not exist")
        options = e.get("options") or []
        if not isinstance(options, list):
            rep.error(where, "options must be a list")
            options = []
        for i, opt in enumerate(options):
            ow = f"{where} option {i}"
            if not isinstance(opt, dict):
                rep.error(ow, "option must be an object")
                continue
            for key in opt.keys() - OPTION_FIELDS:
                rep.error(ow, f"unknown option field '{key}'")
            check_text(rep, ow, opt.get("text"), title_win, "option text")
            check_text(rep, ow, opt.get("result"), result_win, "option result")
            check_effects(rep, ow, opt.get("effects"), attrs)
            check_flags(rep, ow, opt.get("flags_add"), vocab)
            # An option's flags must match what that option does: a refusal
            # option must not grant the flag of accepting (checked by the
            # vocabulary + review; structural part: flags need an effect or
            # a narrative result that mentions them is out of scope here).
        # Fallback pool: unconditional, repeatable, no predecessor gate.
        if not e.get("cond") and not e.get("once") and prev is None:
            has_branch = bool(e.get("effects")) or any(
                isinstance(o, dict) and o.get("effects") for o in options)
            if has_branch:
                fallback[e.get("stage")] += 1

    minimum = cfg.get("fallback_min_per_stage", 0)
    for stage in stages:
        if fallback[stage] < minimum:
            rep.error("fallback", f"stage '{stage}' has {fallback[stage]} "
                                  f"unconditional events (min {minimum})")
    return rep, fallback


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        data = load_json(args.input)
        cfg = load_json(args.config)
        events = data["events"] if isinstance(data, dict) else data
    except (OSError, json.JSONDecodeError, KeyError) as exc:
        print(f"ERROR {exc}")
        return 2
    rep, fallback = validate(events, cfg)
    if args.report:
        args.report.write_text(json.dumps(
            {"errors": rep.errors, "warnings": rep.warnings,
             "fallback_counts": dict(fallback)},
            ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"checked {len(events)} events")
    print(f"errors: {len(rep.errors)}  warnings: {len(rep.warnings)}")
    for msg in rep.errors[:80]:
        print("  ERROR", msg)
    for msg in rep.warnings[:20]:
        print("  WARN", msg)
    return 1 if rep.errors else 0


if __name__ == "__main__":
    sys.exit(main())
