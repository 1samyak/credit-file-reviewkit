# Credit File Review Kit

A small, offline reference implementation for comparing authorized credit-file snapshots and preparing a human-reviewed evidence packet. It never decides whether a record is correct, computes a score, contacts a bureau, or sends a correction.

## Try the fictional demo

Python 3.11+, no runtime dependencies, no accounts or network.

```sh
python -m credit_file_reviewkit review examples/fictional-files.json
python -m credit_file_reviewkit packet examples/fictional-files.json examples/selection.json
python -m unittest discover -s tests -v
```

With the build backend available locally, install with `python -m pip install .` and use `credit-file-reviewkit review ...` or `credit-file-reviewkit packet ...`. stdout is JSON; successful analysis returns 0 even when candidates exist. Invalid input returns 2 and a generic error without echoing supplied values. No files are written by the program.

## Input contract (JSON schema version 1)

Top-level object has exactly `version: 1`, `files` (one to 100) and optional `evidence` (array). All identifiers must be caller-generated opaque aliases matching `[a-z][a-z0-9_-]{0,63}`; the parser validates syntax, not whether an alias actually contains sensitive information.

Each file:

| Field | Meaning |
|---|---|
| file_id | Unique local alias |
| identity_scope | Shared caller-managed canonical identity and account namespace |
| subject_id | Explicit opaque subject alias, never name or government ID |
| identity_confirmed | Caller attests the identity and account mapping was reviewed; this tool cannot verify it |
| as_of | Canonical ISO calendar date YYYY-MM-DD for the snapshot |
| records | Array of account objects |

Each record requires `account_id` (canonical within scope), `currency` (three uppercase letters), and `minor_digits` (0–6), plus optional nullable `balance_minor` (signed integer in declared decimal units, bounded to ±10^18), `status` (open, closed, current, delinquent, unknown), `opened_on`, `closed_on` (ISO calendar dates). Currency syntax is not an ISO registry lookup; units are caller-attested. No float, exchange conversion, inference, or automatic account mapping. Keep field meanings consistent across sources; if statuses or liability conventions aren't aligned, don't give files the same identity scope. Unknown fields and duplicate JSON keys are rejected. Limit: 8 MB per CLI JSON file, 20,000 records across files, 100,000 generated findings.

Optional evidence array contains only `evidence_id` (opaque alias), `kind` (statement, contract, correspondence, receipt, other), `captured_on` (ISO date). Do not include links, file paths, raw evidence, notes or PII. Keep evidence documents elsewhere under appropriate access control.

## Comparison rules

* An unconfirmed file is never cross-compared. Only confirmed files with identical identity scope, subject alias and snapshot date are grouped; unpaired file count indicates when there is no matching comparison. Different dates, scopes and subjects are not presumed discrepancies.
* Duplicate account aliases within a file yield an ambiguity candidate. That account is not compared across that entire group, rather than selecting a record arbitrarily.
* Records group by explicit canonical account alias. Absence in another file is a review candidate, not evidence of omission; files may have partial coverage.
* Cross-file contradictions compare known values only. Balance comparison additionally requires identical currency and declared minor unit precision. Unknown status or absent facts are not converted into values.
* Internal checks flag missing balance/status/opened date, reversed dates, dates later than the snapshot, and a closed status with no closed date. An omitted closure date by itself is not a candidate.

Review output contains only positional input references (zero-based file and record indices; null record index denotes a file-level finding), code/field labels, counts and a canonical input SHA-256 fingerprint. Fingerprint is a local integrity binding, not anonymization or a signature. Finding IDs are deterministic for the same input ordering, not persistent cross-snapshot identifiers.

## Prepare a packet for human review

1. Read the candidate report against the original input locally. Verify identities and the meaning of compared data.
2. Copy the review input fingerprint into a selection object and explicitly pair finding IDs with evidence aliases. Example:
   ```json
   {
     "input_fingerprint": "<copy from review JSON>",
     "selected": [
       {"finding_id":"f000001","evidence_ids":["evidence_demo"]}
     ]
   }
   ```
3. Run packet with the exact same input. A changed input will reject a stale selection. Output retains only candidate type, positional references and the selected evidence metadata. No record values, account/subject/file aliases, raw document, fingerprint or actual correction language is attached.
4. Inspect the packet independently. Evidence metadata is caller-supplied and not verified. Preserve the original input separately and securely if required for review; positional references alone do not establish any fact.

## Scope and safety

This is an experimental review tool, not a credit bureau integration, reporting service, regulated advice, or a compliance certification. No bureau-specific formats, authentication, encryption at rest, user access control, file redaction or document verification are implemented. No automatic claim, dispute, correction, sending, credit scoring or guarantee. Outputs can still contain sensitive metadata or reveal facts through finding types and record positions; do not share without review. Use synthetic data or data you are explicitly authorized to process. The examples are entirely fictional.

Apache-2.0. Contributions should preserve deterministic behavior, explicit evidence limits, and the review-only boundary.
