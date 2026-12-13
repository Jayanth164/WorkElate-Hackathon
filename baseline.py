"""Optional Python 3.9+ starter. Add your logic to prepare() and answer()."""
import argparse
import json
import re
from datetime import datetime
from pathlib import Path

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

def prepare(tables):
    active_staff = {(row["org"], row["staff"]) for row in tables["staff"]
                    if row["active"]}
    aliases = {}
    for row in tables["aliases"]:
        key = (row["org"], normalize_email(row["email"]))
        start = parse_timestamp(row["start"])
        end = parse_timestamp(row["end"]) if row["end"] is not None else None
        aliases.setdefault(key, set()).add((start, end, row["staff"], row["id"]))
    context = {"active_staff": active_staff, "aliases": aliases}
    context["tickets"] = build_ticket_index(tables.get("mail", ()), context)
    context["dispatch"] = build_dispatch_index(tables.get("dispatch", ()))
    context["notes"] = build_note_index(tables.get("notes", ()))
    return context

def resolve_alias(org, email, at, context):
    """Return the unique active alias at the requested instant, if any."""
    key = (org, normalize_email(email))
    match = None
    for start, end, staff, alias_id in context["aliases"].get(key, ()):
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
    return int(match[1]), match[2]

def build_ticket_index(mail, context):
    tickets = {}
    for row in mail:
        if row["sender"] != "tickets@tamarind.example":
            continue
        ticket = parse_ticket(row["body"], SERVICE_DAY)
        if ticket is None:
            continue
        sent = parse_timestamp(row["sent"])
        owner = resolve_alias(row["org"], row["to"], sent, context)
        if owner is None:
            continue
        number, trip = ticket
        available = max(sent, parse_timestamp(row["received"]))
        proof = {"mail": row["id"], "alias": owner["alias"], "trip": trip}
        key = (row["org"], owner["staff"])
        tickets.setdefault(key, []).append((available, (number, sent), proof))
    return tickets

def resolve_passage(org, staff, at, context):
    best_rank = passage = None
    for available, rank, proof in context["tickets"].get((org, staff), ()):
        if available > at:
            continue
        if best_rank is None or rank > best_rank:
            best_rank, passage = rank, proof
        elif rank == best_rank and proof != passage:
            # No further tie-breaker is specified for conflicting evidence.
            passage = None
    return passage

def build_dispatch_index(records):
    index = {}
    for row in records:
        if (row["kind"], row["status"]) not in (("sheet", "approved"),
                                               ("marshal", "confirmed")):
            continue
        key = (row["org"], row["trip"], row["day"], row["kind"])
        posted = parse_timestamp(row["at"])
        end = row["access_ends"]
        expires = parse_timestamp(end) if end is not None else None
        index.setdefault(key, []).append((posted, expires, row))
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
    sheet = select_dispatch(index.get((org, trip, service_day, "sheet"), ()), at)
    if sheet is None:
        return None
    marshal = select_dispatch(index.get((org, trip, service_day, "marshal"), ()), at)
    agreed = marshal is not None and marshal["gate"] == sheet["gate"]
    return {
        "route": sheet["route"],
        "gate": sheet["gate"] if agreed else None,
        "sheet": sheet["id"],
        "marshal": marshal["id"] if marshal is not None else None,
    }

def build_note_index(records):
    by_source = {}
    for row in records:
        key = (row["org"], row["owner"], row["id"])
        start = parse_timestamp(row["start"])
        forgot = row.get("forgot")
        end = parse_timestamp(forgot) if forgot is not None else None
        # A stale replay must never extend access to a revoked source.
        if key in by_source:
            previous_start, previous_end, previous = by_source[key]
            if previous is None or start != previous_start or row["text"] != previous["text"]:
                by_source[key] = (start, end, None)
                continue
            if previous_end is not None and (end is None or previous_end < end):
                end = previous_end
        by_source[key] = (start, end, row)
    index = {}
    for (org, owner, _), (start, end, row) in by_source.items():
        if row is not None:
            index.setdefault((org, owner), []).append((start, end, row))
    return index

def resolve_note(org, staff, at, context):
    """Recheck eligibility on every request, including historical replays."""
    latest = selected = None
    for start, end, row in context["notes"].get((org, staff), ()):
        if not is_visible(at, start, end):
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
    context = prepare({name: list(read(args.folder, name)) for name in TABLES})
    for q in read(args.folder, "questions"):
        result = answer(q, context)
        print(json.dumps(dict(result, q=q["id"]), allow_nan=False))

if __name__ == "__main__":
    main()
