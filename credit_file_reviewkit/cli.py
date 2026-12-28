"""Local JSON CLI; errors omit supplied values."""
import argparse
import json
from pathlib import Path
import sys
from .review import review, packet, ValidationError

def _pairs(pairs):
    result = {}
    for k,v in pairs:
        if k in result:
            raise ValidationError("duplicate JSON key")
        result[k] = v
    return result

def _constant(_):
    raise ValidationError("non-finite JSON constant")

def load(path):
    with Path(path).open("rb") as f:
        raw = f.read(8_000_001)
    if len(raw) > 8_000_000:
        raise ValidationError("input exceeds 8 MB local limit")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_constant)

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sp = p.add_subparsers(dest="action", required=True)
    for name in ("review","packet"):
        sub = sp.add_parser(name)
        sub.add_argument("input", help="authorized JSON input file")
        if name == "packet":
            sub.add_argument("selection", help="JSON selection bound to review input fingerprint")
    args = p.parse_args(argv)
    try:
        doc = load(args.input)
        result = review(doc) if args.action == "review" else packet(doc, load(args.selection))
        print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
        return 0
    except (ValidationError, UnicodeError, json.JSONDecodeError, OSError, RecursionError, ValueError):
        print("Invalid input or unavailable local file; check documented schema and limits.", file=sys.stderr)
        return 2
