"""Strict, deterministic comparison of explicitly aligned synthetic/authorized files."""
from collections import defaultdict
from datetime import date
import hashlib
import json
import re

class ValidationError(ValueError):
    """Input is not safely comparable."""

TOKEN = re.compile(r"[a-z][a-z0-9_-]{0,63}", re.ASCII)
CCY = re.compile(r"[A-Z]{3}", re.ASCII)
STATUSES = {"open", "closed", "unknown", "delinquent", "current"}
KINDS = {"statement", "contract", "correspondence", "receipt", "other"}
FIELDS = ("balance_minor", "status", "opened_on", "closed_on")
FIELDS_MONEY = {"balance_minor"}

def obj(x, required, optional=()):
    if not isinstance(x, dict) or not set(required) <= set(x) <= set(required)|set(optional):
        raise ValidationError("invalid object fields")
    return x

def token(x):
    if not isinstance(x, str) or TOKEN.fullmatch(x) is None:
        raise ValidationError("expected opaque lowercase identifier")
    return x

def day(x):
    if not isinstance(x, str):
        raise ValidationError("expected canonical date")
    try:
        d = date.fromisoformat(x)
    except ValueError:
        raise ValidationError("expected canonical date") from None
    if d.isoformat() != x:
        raise ValidationError("expected canonical date")
    return x

def seq(x):
    if not isinstance(x, list):
        raise ValidationError("expected array")
    if len(x) > 20000:
        raise ValidationError("array size exceeds local limit")
    return x

def integer(x, lo, hi):
    if type(x) is not int or not lo <= x <= hi:
        raise ValidationError("integer outside allowed range")
    return x

def parse(doc):
    obj(doc, ("version","files"), ("evidence",))
    if type(doc["version"]) is not int or doc["version"] != 1:
        raise ValidationError("unsupported schema version")
    files, evidence, seen = [], {}, set()
    for f in seq(doc["files"]):
        obj(f, ("file_id","identity_scope","subject_id","identity_confirmed","as_of","records"))
        for k in ("file_id","identity_scope","subject_id"):
            token(f[k])
        if f["file_id"] in seen:
            raise ValidationError("duplicate file identifier")
        seen.add(f["file_id"])
        if type(f["identity_confirmed"]) is not bool:
            raise ValidationError("expected boolean identity confirmation")
        day(f["as_of"])
        records = []
        for r in seq(f["records"]):
            obj(r, ("account_id","currency","minor_digits"), FIELDS)
            token(r["account_id"])
            if not isinstance(r["currency"], str) or not CCY.fullmatch(r["currency"]):
                raise ValidationError("expected explicit three-letter currency")
            integer(r["minor_digits"], 0, 6)
            for k in FIELDS:
                v = r.get(k)
                if v is None:
                    continue
                if k in FIELDS_MONEY:
                    integer(v, -(10**18), 10**18)
                elif k == "status":
                    if not isinstance(v, str) or v not in STATUSES:
                        raise ValidationError("invalid status")
                else:
                    day(v)
            records.append(dict(r))
        files.append({**f, "records":records})
    if not files or len(files) > 100:
        raise ValidationError("one to one hundred files required")
    if sum(len(f["records"]) for f in files) > 20000:
        raise ValidationError("record count exceeds local limit")
    for e in seq(doc.get("evidence", [])):
        obj(e, ("evidence_id","kind","captured_on"))
        key = token(e["evidence_id"])
        if key in evidence or not isinstance(e["kind"], str) or e["kind"] not in KINDS:
            raise ValidationError("invalid evidence metadata")
        day(e["captured_on"])
        evidence[key] = dict(e)
    return files, evidence

def _findings(files):
    out = []
    def add(code, refs, field=None):
        item = {"finding_id":f"f{len(out)+1:06d}", "code":code,
                "record_refs":[{"file_index":i,"record_index":j} for i,j in sorted(refs)]}
        if field is not None:
            item["field"] = field
        out.append(item)
        if len(out) > 100000:
            raise ValidationError("finding count exceeds local limit")
    buckets = defaultdict(dict)
    for i, f in enumerate(files):
        if not f["identity_confirmed"]:
            add("identity_unconfirmed", [(i,None)])
        groups = defaultdict(list)
        for j,r in enumerate(f["records"]):
            groups[r["account_id"]].append(j)
            for k in FIELDS:
                if k in {"closed_on"}:
                    continue  # absent closure date is not generally a missing fact
                if r.get(k) is None or (k == "status" and r[k] == "unknown"):
                    add("missing_field", [(i,j)], k)
            if r.get("closed_on") and r.get("opened_on") and r["closed_on"] < r["opened_on"]:
                add("date_order_conflict", [(i,j)])
            if any(r.get(k) and r[k] > f["as_of"] for k in ("opened_on","closed_on")):
                add("date_after_snapshot", [(i,j)])
            if r.get("status") == "closed" and not r.get("closed_on"):
                add("closed_without_date", [(i,j)], "closed_on")
        for aid, indexes in groups.items():
            if len(indexes) > 1:
                add("ambiguous_duplicate_account", [(i,j) for j in indexes])
        if f["identity_confirmed"]:
            scope = (f["identity_scope"],f["subject_id"],f["as_of"])
            buckets[scope][i] = groups
    # Comparison only within verified caller-controlled subject/scope/date groups.
    for group in buckets.values():
        if len(group) < 2:
            continue
        accounts = sorted(set().union(*(set(x) for x in group.values())))
        for aid in accounts:
            refs = [(i, j) for i, g in group.items() for j in g.get(aid, [])]
            if any(len(g.get(aid, [])) > 1 for g in group.values()):
                continue  # never pick a winner, even against other unique records
            if len(refs) != len(group):
                add("account_not_present_in_all_files", refs)
            records = [(i,j,files[i]["records"][j]) for i,j in refs]
            if len(records) < 2:
                continue
            money_units = {(r["currency"],r["minor_digits"]) for i,j,r in records}
            if len(money_units) != 1:
                add("incompatible_money_units", refs, "balance_minor")
            for k in FIELDS:
                if k in FIELDS_MONEY and len(money_units) != 1:
                    continue
                known = [(i,j,r[k]) for i,j,r in records if r.get(k) is not None
                         and not (k == "status" and r[k] == "unknown")]
                if len({v for i,j,v in known}) > 1:
                    add("contradictory_values", [(i,j) for i,j,v in known], k)
    # Different scopes/dates may legitimately describe different things, not disputes.
    comparable_groups = sum(len(g) >= 2 for g in buckets.values())
    return out, comparable_groups, sum(len(g) for g in buckets.values() if len(g) == 1)

def _fingerprint(doc):
    canonical = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

def review(doc):
    files, _ = parse(doc)
    findings, groups, unpaired = _findings(files)
    return {"version":1,"purpose":"review_only","input_file_count":len(files),
            "comparison_group_count":groups,"unpaired_confirmed_file_count":unpaired,
            "input_fingerprint":_fingerprint(doc),"findings":findings,
            "limitations":["Candidates are not verified errors.",
              "Only explicitly confirmed same-scope same-subject same-date files are compared.",
              "Absence may reflect partial coverage; no credit score, advice or decision."]}

def packet(doc, selection):
    """Select finding IDs and evidence IDs explicitly. Never attach raw records."""
    files, evidence = parse(doc)
    findings, _, _ = _findings(files)
    obj(selection, ("input_fingerprint","selected"))
    if selection["input_fingerprint"] != _fingerprint(doc):
        raise ValidationError("selection does not match this input snapshot")
    selected = selection["selected"]
    by_id = {f["finding_id"]:f for f in findings}
    if not seq(selected):
        raise ValidationError("select at least one candidate")
    output, seen = [], set()
    for s in selected:
        obj(s, ("finding_id","evidence_ids"))
        fid = token(s["finding_id"])
        if fid in seen or fid not in by_id:
            raise ValidationError("unknown or repeated finding")
        seen.add(fid)
        ids = [token(x) for x in seq(s["evidence_ids"])]
        if not ids or len(set(ids)) != len(ids) or any(x not in evidence for x in ids):
            raise ValidationError("select distinct known evidence IDs")
        output.append({"candidate":by_id[fid],
                       "evidence_metadata":[evidence[x] for x in sorted(ids)]})
    return {"version":1,"purpose":"review_only","items":output,
            "notice":"Human review required. No claim is asserted, evidence content inspected, or packet sent."}
