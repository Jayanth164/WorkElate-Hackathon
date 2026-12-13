"""Optional Python 3.9+ starter. Add your logic to prepare() and answer()."""
import argparse
import hashlib
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import NamedTuple, Optional

TABLES = ['aliases', 'dispatch', 'mail', 'notes', 'staff']
GROUPS = ['identity', 'passage', 'decision', 'note']
SERVICE_DAY = "2026-12-14"  # All shifts in GUIDE.md share this India service day.
TICKET = re.compile(r"Pass ([0-9]+) \| (?:Board ([^\s|]+)|Cancel) \| ([0-9]{4}-[0-9]{2}-[0-9]{2})")

def read(folder, name):
    with (folder / (name + ".jsonl")).open(encoding="utf-8") as records:
        for line in records:
            if line.strip():
                yield json.loads(line)

def parse_timestamp(value):
    # Python 3.9's fromisoformat requires a numeric UTC offset.
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    instant = datetime.fromisoformat(value)
    if instant.utcoffset() is None:
        raise ValueError("Timestamp requires a UTC offset")
    return instant

def is_visible(at, start, end):
    return start <= at and (end is None or at < end)

def normalize_email(email):
    return email.casefold()

_REQUIRED = {
    "staff": ("staff", "active"),
    "aliases": ("staff", "email", "start", "end"),
    "mail": ("sender", "to", "sent", "received", "body"),
    "dispatch": ("trip", "route", "day", "kind", "status", "revision", "gate",
                 "at", "access_ends"),
    "notes": ("owner", "text", "start"),
}

def _valid_update(table, row):
    """Validate flat source records, independently of business eligibility."""
    if table not in TABLES or not isinstance(row, dict):
        return False
    for field in ("org", "id", *_REQUIRED[table]):
        if field not in row:
            return False
        value = row[field]
        if field in ("end", "access_ends") and value is None:
            continue
        if field == "active":
            if type(value) is not bool:
                return False
        elif field in ("revision", "gate"):
            if type(value) is not int:
                return False
        elif not isinstance(value, str) or (field not in ("body", "text") and not value.strip()):
            return False
    for key, value in row.items():
        if not isinstance(key, str) or type(value) not in (str, int, float, bool, type(None)):
            return False
        if key in ("name", "subject", "thread", "departure") and not isinstance(value, str):
            return False
        if key in ("start", "end", "sent", "received", "at", "access_ends", "forgot"):
            if value is not None:
                if not isinstance(value, str):
                    return False
                parse_timestamp(value)
    if table == "dispatch":
        return (row["kind"] in ("sheet", "marshal")
                and date.fromisoformat(row["day"]).isoformat() == row["day"])
    return True

def _payload(row):
    """Ignore JSON key order and formatting only. Preserve all fields, exact
    strings (including case, offsets and whitespace), types and explicit nulls.
    """
    return json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()

def _track_sources(table, rows, sources):
    for row in rows:
        # Some minimal batch fixtures omit source IDs. They cannot be replayed.
        if "id" in row:
            key = (table, row["org"], row["id"])
            digest = hashlib.sha256(_payload(row)).digest()
            if table == "mail" and sources.get(key) == digest:
                continue
            if sources.setdefault(key, digest) != digest:
                sources[key] = None  # Ambiguous snapshot, never pick by arrival order.
        yield row

def apply_update(context, table, record):
    """Apply mail, dispatch and note inserts immediately and stage other source types."""
    if "update_metrics" not in context:
        raise ValueError("Updates require a context prepared with track_updates=True")
    metrics = context["update_metrics"]
    if table == "mail":
        mail_counts = metrics.setdefault("mail", dict(
            accepted=0, duplicate=0, rejected=0, conflict=0, invalid=0,
            boarding=0, cancellation=0, filtered_sender=0, filtered_ticket=0,
            unresolved=0, alias_candidates=0, passage_candidates=0, disk_rereads=0))

    def finish(status):
        outcome = "rejected" if status in ("invalid", "conflict") else status
        metrics[outcome] += 1
        if table == "mail":
            mail_counts[outcome] += 1
            if outcome == "rejected":
                mail_counts[status] += 1
        if table == "dispatch":
            counts = metrics.setdefault("dispatch", dict(accepted=0, duplicate=0,
                                                          rejected=0, candidates=0))
            counts[outcome] += 1
        return status

    try:
        if not _valid_update(table, record):
            raise ValueError
        payload = _payload(record)
    except (ValueError, TypeError, OverflowError):
        return finish("invalid")

    key = (table, record["org"], record["id"])
    digest = hashlib.sha256(payload).digest()
    sources = context["sources"]
    if key in sources:
        return finish("duplicate" if sources[key] == digest else "conflict")

    if table == "mail":
        # Stage only this event. Publish its two buckets and digest together.
        changes = []
        outcome = _index_mail(context["tickets"], record, context, mail_counts, changes)
        changes.append((sources, key, digest))
        _commit_mail(changes)
        mail_counts[outcome] += 1
        return finish("accepted")
    elif table == "dispatch":
        _index_dispatch(context["dispatch"], record.copy())
    elif table == "notes":
        start, end = _note_interval(record)
        bucket = (record["org"], record["owner"])
        context["notes"].setdefault(bucket, []).append((start, end, record.copy()))
    else:
        context["pending"][key] = payload
    sources[key] = digest
    return finish("accepted")

def prepare(tables, *, track_updates=True):
    """Build indexes in one pass per table. Batch-only callers can skip source tracking."""
    sources = {}
    if track_updates:
        tables = {name: _track_sources(name, tables.get(name, ()), sources)
                  for name in TABLES}
    active_staff = {(row["org"], row["staff"]) for row in tables["staff"]
                    if row["active"]}
    aliases = {}
    for row in tables["aliases"]:
        key = (row["org"], normalize_email(row["email"]))
        start = parse_timestamp(row["start"])
        end = parse_timestamp(row["end"]) if row["end"] is not None else None
        aliases.setdefault(key, set()).add((start, end, row["staff"], row["id"]))
    context = {"active_staff": active_staff, "aliases": aliases}
    if track_updates:
        context["tickets_by_recipient"] = {}
    context["tickets"] = build_ticket_index(tables.get("mail", ()), context)
    context["dispatch"] = build_dispatch_index(tables.get("dispatch", ()))
    context["notes"] = build_note_index(tables.get("notes", ()))
    if track_updates:
        context.update(sources=sources, pending={}, note_revocations={},
                       update_metrics={"accepted": 0, "duplicate": 0, "rejected": 0})
    return context

def resolve_alias(org, email, at, context, *, mail_counts=None):
    """Return the unique active alias at the requested instant, if any."""
    key = (org, normalize_email(email))
    match = None
    for start, end, staff, alias_id in context["aliases"].get(key, ()):
        if mail_counts is not None:
            mail_counts["alias_candidates"] += 1
        if (org, staff) in context["active_staff"] and is_visible(at, start, end):
            if match is not None:
                return None
            match = {"staff": staff, "alias": alias_id}
    return match

def parse_ticket(body, service_day):
    """Return (numeric pass, trip or None), or None for an invalid first line."""
    lines = body.splitlines()
    match = TICKET.fullmatch(lines[0]) if lines else None
    if not match or match[3] != service_day:
        return None
    # Bound decimal conversion even on interpreters without a built-in limit.
    digits = match[1].lstrip("0") or "0"
    if len(digits) > 4300:
        return None
    try:
        return int(digits), match[2]
    except ValueError:
        return None

class RecipientTicket(NamedTuple):
    """Organisation and normalized address are held in the index key."""
    mail: str
    sent: datetime
    received: datetime
    number: int
    trip: Optional[str]
    staff: Optional[str]
    alias: Optional[str]

def _commit_mail(changes):
    """Restore the previous bucket references if a live write fails."""
    missing = object()
    undo = []
    try:
        for index, key, value in changes:
            undo.append((index, key, index.get(key, missing)))
            index[key] = value
    except Exception:
        for index, key, old in reversed(undo):
            if old is missing:
                index.pop(key, None)
            else:
                index[key] = old
        raise

def _index_mail(tickets, row, context, mail_counts=None, changes=None):
    """Process one source in memory. Finish parsing and ownership lookup before insertion."""
    if row["sender"] != "tickets@tamarind.example":
        return "filtered_sender"
    ticket = parse_ticket(row["body"], SERVICE_DAY)
    if ticket is None:
        return "filtered_ticket"
    number, trip = ticket
    sent = parse_timestamp(row["sent"])
    received = parse_timestamp(row["received"])
    org = row["org"]
    owner = resolve_alias(org, row["to"], sent, context, mail_counts=mail_counts)
    staff = owner["staff"] if owner else None
    alias = owner["alias"] if owner else None
    if owner:
        proof = {"mail": row["id"], "alias": alias, "trip": trip}
        candidate = (max(sent, received), (number, sent), proof)

    def add(index, key, item):
        if changes is None:
            index.setdefault(key, []).append(item)
        else:
            changes.append((index, key, [*index.get(key, ()), item]))

    recipients = context.get("tickets_by_recipient")
    if recipients is not None:
        key = (org, normalize_email(row["to"]))
        metadata = RecipientTicket(row["id"], sent, received, number, trip, staff, alias)
        add(recipients, key, metadata)
    if owner is None:
        return "unresolved"
    add(tickets, (org, staff), candidate)
    return "cancellation" if trip is None else "boarding"

def build_ticket_index(mail, context):
    tickets = {}
    for row in mail:
        _index_mail(tickets, row, context)
    return tickets

def resolve_passage(org, staff, at, context):
    best_rank = passage = None
    candidates = context["tickets"].get((org, staff), ())
    counts = context.get("update_metrics", {}).get("mail")
    if counts and counts["accepted"]:
        counts["passage_candidates"] += len(candidates)
    for available, rank, proof in candidates:
        if available > at:
            continue
        if best_rank is None or rank > best_rank:
            best_rank, passage = rank, proof
        elif rank == best_rank and proof != passage:
            # No further tie-breaker is specified for conflicting evidence.
            passage = None
    return passage.copy() if passage is not None else None

def _index_dispatch(index, row):
    if (row["kind"], row["status"]) not in (("sheet", "approved"),
                                           ("marshal", "confirmed")):
        return
    key = (row["org"], row["trip"], row["day"], row["kind"])
    posted = parse_timestamp(row["at"])
    end = row["access_ends"]
    expires = parse_timestamp(end) if end is not None else None
    index.setdefault(key, []).append((posted, expires, row))

def build_dispatch_index(records):
    index = {}
    for row in records:
        _index_dispatch(index, row)
    return index

def select_dispatch(records, at):
    best_rank = selected = None
    for posted, expires, row in records:
        if not is_visible(at, posted, expires):
            continue
        rank = (row["revision"], posted)
        if best_rank is None or rank > best_rank:
            best_rank, selected = rank, row
        elif rank == best_rank and row != selected:
            # An exact replay is harmless, but distinct tied sources are ambiguous.
            selected = None
    return selected

def resolve_decision(org, trip, service_day, at, context):
    index = context["dispatch"]
    sheets = index.get((org, trip, service_day, "sheet"), ())
    marshals = index.get((org, trip, service_day, "marshal"), ())
    sheet = select_dispatch(sheets, at)
    # Selection scans every row, including rows excluded by time boundaries.
    counts = context.get("update_metrics", {}).get("dispatch")
    if counts and counts["accepted"]:
        counts["candidates"] += len(sheets) + (len(marshals) if sheet else 0)
    if sheet is None:
        return None
    marshal = select_dispatch(marshals, at)
    agreed = marshal is not None and marshal["gate"] == sheet["gate"]
    return {
        "route": sheet["route"],
        "gate": sheet["gate"] if agreed else None,
        "sheet": sheet["id"],
        "marshal": marshal["id"] if marshal is not None else None,
    }

def _note_interval(row):
    forgot = row.get("forgot")
    return parse_timestamp(row["start"]), parse_timestamp(forgot) if forgot is not None else None

def revoke_note(context, org, owner, source_id, forgot):
    """Trusted local operation only. The caller must authorize the scoped cutoff.

    Keep the earliest instruction even if the source arrives later. Never
    replace source payloads or relax their own forgot timestamps.
    """
    if "note_revocations" not in context:
        raise ValueError("Revocation requires track_updates=True")
    if not all(isinstance(v, str) and v.strip() for v in (org, owner, source_id, forgot)):
        return "invalid"
    try:
        cutoff = parse_timestamp(forgot)
    except (ValueError, OverflowError):
        return "invalid"
    key = (org, owner, source_id)
    revocations = context["note_revocations"]
    previous = revocations.get(key)
    if previous is not None and cutoff >= previous:
        return "duplicate" if cutoff == previous else "unchanged"
    revocations[key] = cutoff
    return "accepted"

def build_note_index(records):
    by_source = {}
    for row in records:
        key = (row["org"], row["owner"], row["id"])
        start, end = _note_interval(row)
        # A stale replay must never extend access to a revoked source.
        if key in by_source:
            previous_start, previous_end, previous = by_source[key]
            if previous is None or start != previous_start or row["text"] != previous["text"]:
                by_source[key] = (start, end, None)
                continue
            if previous_end is not None and (end is None or previous_end < end):
                end = previous_end
        by_source[key] = (start, end, row.copy())
    index = {}
    for (org, owner, _), (start, end, row) in by_source.items():
        if row is not None:
            index.setdefault((org, owner), []).append((start, end, row))
    return index

def resolve_note(org, staff, at, context):
    """Recheck eligibility on every request, including historical replays."""
    latest = selected = None
    revocations = context.get("note_revocations", {})
    for start, end, row in context["notes"].get((org, staff), ()):
        if not is_visible(at, start, end):
            continue
        cutoff = revocations.get((org, staff, row["id"]))
        if cutoff is not None and at >= cutoff:
            continue
        if latest is None or start > latest:
            latest, selected = start, row
        elif start == latest and row != selected:
            # Withhold distinct tied notes instead of relying on input order.
            selected = None
    if selected is None:
        return None
    return {"source": selected["id"], "text": selected["text"]}

def answer(question, context):
    at = parse_timestamp(question["at"])
    identity = resolve_alias(question["org"], question["login"], at, context)
    passage = None
    if identity is not None:
        passage = resolve_passage(question["org"], identity["staff"], at, context)
    decision = None
    note = None
    if passage is not None and passage["trip"] is not None:
        decision = resolve_decision(question["org"], passage["trip"], SERVICE_DAY, at, context)
        note = resolve_note(question["org"], identity["staff"], at, context)
    return {"identity": identity, "passage": passage, "decision": decision, "note": note}

def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, help="Directory containing questions.jsonl")
    cli.add_argument("--inspect", action="store_true", help="List counts and exit")
    args = cli.parse_args()
    if args.inspect:
        for name in TABLES + ["questions"]:
            print(name, sum(1 for _ in read(args.folder, name)))
        print("Output fields", "q", *GROUPS)
        return
    context = prepare({name: read(args.folder, name) for name in TABLES}, track_updates=False)
    for q in read(args.folder, "questions"):
        result = answer(q, context)
        print(json.dumps(dict(result, q=q["id"]), allow_nan=False))

if __name__ == "__main__":
    main()
