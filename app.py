"""Local, fictional pilot demo. Launch with python -m streamlit run app.py."""
import csv
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
import re

import streamlit as st
import starter as mira
import mira_gemini as gemini

ROOT = Path(__file__).resolve().parent
PILOT = ROOT / "data" / "1000" / "shuttle"
IST = timezone(timedelta(hours=5, minutes=30))
NORMAL = "x533bdceab273"
PRIVATE = "xe4ca7b16a790"
NOTE_ID = "x5a5509b49dd9"
# Only source references live here. Each case is independent.
EVENTS = {
    "Missing marshal": (NORMAL, "dispatch", "x25b84a284daa", "Receive confirmation"),
    "Approved dispatch sheet": (NORMAL, "dispatch", "x144af52098a5", "Publish sheet"),
    "Conflicting gates": ("xd547d3966b33", "dispatch", "xa56deb0a4f8c", "Receive marshal report"),
    "New boarding email": (NORMAL, "mail", "x73f783c541e9", "Receive boarding email"),
    "Higher-pass cancellation": ("xb9e1dab8fe5c", "mail", "x52965df424b7", "Receive cancellation"),
    "Duplicate replay": ("xb9e1dab8fe5c", "mail", "x52965df424b7", "Replay Event"),
}
REPLAY = "Duplicate replay"
S = st.session_state

STYLE = """
<style>
.stApp {background:#f5f7fc;color:#142541}
[data-testid="stSidebar"] {background:#fff;border-right:1px solid #dee5f2}
.block-container {max-width:1140px;padding-top:3.75rem}
h1,h2,h3 {letter-spacing:-.035em;color:#13274a}
div[data-testid="stVerticalBlockBorderWrapper"],div[data-testid="stMetric"] {
 background:white;border:1px solid #dde5f1;border-radius:18px}
div[data-testid="stMetric"] {padding:16px}
button[kind="primary"] {background:#4338ca;border-color:#4338ca;border-radius:11px}
.brand {font-size:1.75rem;font-weight:850;letter-spacing:.12em;color:#302b98}
.eyebrow {font-size:.75rem;letter-spacing:.11em;text-transform:uppercase;
 font-weight:750;color:#5146c6;margin-bottom:.5rem}
.ticket {background:linear-gradient(115deg,#102348,#263878);color:white;
 padding:clamp(18px,3vw,34px);border-radius:20px;box-shadow:0 10px 24px #19285414}
.ticket .badge {display:inline-block;padding:5px 12px;border-radius:30px;
 font-size:.79rem;font-weight:700;background:#fff1c6;color:#77410d}
.ticket .ok {color:#065f46;background:#b9f5df}
.ticket .stop {color:#8e1e31;background:#ffe1e6}
.ticket .headline {font-size:clamp(1.8rem,4vw,3.6rem);font-weight:750;
 line-height:1.14;letter-spacing:-.04em;margin:18px 0 10px}
.ticket .details {border-top:1px dashed #ffffff55;padding-top:16px;margin-top:20px;
 display:flex;gap:24px;flex-wrap:wrap;font-weight:600}
.ticket small {color:#cbd5ff;display:block;font-weight:400}
</style>
"""


def context(exclude=None):
    def rows(table):
        for row in mira.read(PILOT, table):
            if (table, row["org"], row["id"]) != exclude:
                yield row
    return mira.prepare({k: rows(k) for k in mira.TABLES}, track_updates=True)


def source(table, org, record_id):
    row, = (r for r in mira.read(PILOT, table)
            if (r["org"], r["id"]) == (org, record_id))
    return row


def initialize():
    if "base" in S:
        return
    base = context()
    names = {(r["org"], r["staff"]): r["name"] for r in mira.read(PILOT, "staff")}
    questions, labels, owners = {}, {}, {}
    for q in mira.read(PILOT, "questions"):
        key = q["id"]
        identity = mira.resolve_alias(q["org"], q["login"], mira.parse_timestamp(q["at"]), base)
        staff = identity["staff"] if identity else None
        name = names.get((q["org"], staff), "Unverified login")
        questions[key] = q
        owners[key] = staff
        labels[key] = f"{name}  ·  {staff or '—'}  ·  {q['org']}  ·  {key}"
    riders = {}
    for key, staff in owners.items():
        org = questions[key]["org"]
        if staff:
            riders.setdefault((org, names[org, staff]), {}).setdefault(staff, []).append(key)
    S.update(names=names, riders=riders, base=base, questions=questions, labels=labels, owners=owners,
             selected=NORMAL, generation=0, revocation=None, asked=None,
             gates={(r["org"], r["id"]): r["gate"] for r in mira.read(PILOT, "dispatch")})


def reset():
    for key in list(S):
        del S[key]


def transport(result):
    # Whitelist only non-note groups, detaching snapshots from backend objects.
    return {k: dict(result[k]) if result[k] else None for k in ("identity", "passage", "decision")}


def banner(q):
    when = mira.parse_timestamp(q["at"]).astimezone(IST)
    st.caption(f"{S.owners[q['id']] or 'Unverified'}  ·  {q['org']}  ·  {q['id']}  ·  "
               f"{when:%d %b %Y · %H:%M} IST")


def describe(result, gates):
    p, d = result["passage"], result["decision"]
    if not result["identity"]:
        return "stop", "Identity unavailable", "Unable to verify", "Check the trusted login."
    if not p:
        return "", "No passage", "No eligible pass", "No boarding evidence at this time."
    if not p["trip"]:
        return "stop", "Cancelled", "Booking cancelled", "No gate is assigned to this pass."
    if not d:
        status = "Dispatch unavailable"
    elif d["gate"] is not None:
        return "ok", "Confirmed", f"Gate {d['gate']}", "Dispatch and marshal confirmation agree."
    elif not d["marshal"]:
        status = "Awaiting marshal"
    else:
        return ("stop", "Conflicting gates", "Gate on hold",
                f"Sheet reports {gates[0]}, marshal reports {gates[1]}. Check with the transport desk.")
    return "", status, "Gate pending", "Check with the transport desk before proceeding."


def show_transport(q, result):
    identity, passage, decision = (result[k] or {} for k in ("identity", "passage", "decision"))
    org = q["org"]
    gates = [S.gates.get((org, decision.get(k))) for k in ("sheet", "marshal")]
    tone, badge, title, message = describe(result, gates)
    number = None
    if passage:
        mail = source("mail", org, passage["mail"])
        ticket = mira.parse_ticket(mail["body"], mira.SERVICE_DAY)
        number = ticket[0] if ticket else None
    facts = [("Employee", identity.get("staff")), ("Route", decision.get("route")),
             ("Pass", number), ("Trip", passage.get("trip"))]
    fields = "".join(f"<div><small>{label}</small>{escape(str(value))}</div>"
                     for label, value in facts if value is not None)
    st.markdown(f'<div class="ticket"><span class="badge {tone}">{badge}</span>'
                f'<div class="headline">{escape(title)}</div>{escape(message)}'
                f'<div class="details">{fields}</div></div>', unsafe_allow_html=True)
    with st.expander("Supporting evidence"):
        for label, value in [("Login alias", identity.get("alias")), ("Mail", passage.get("mail")),
                             ("Recipient alias at send time", passage.get("alias")),
                             ("Dispatch sheet", decision.get("sheet")), ("Marshal", decision.get("marshal"))]:
            st.text(f"{label}   {value or '—'}")
        if decision:
            st.text(f"Sheet gate   {gates[0]}     •     Marshal gate   {gates[1] if gates[1] is not None else '—'}")


def compare_riders():
    groups = sorted(group for group, riders in S.riders.items() if len(riders) > 1)
    preferred = ("TW", "Mira Sen")
    labels = {g: f"{g[1]} · {g[0]} · {len(S.riders[g])} riders" for g in groups}
    group = st.selectbox("Shared employee name", groups,
                         index=groups.index(preferred) if preferred in groups else 0,
                         format_func=labels.get)
    riders = S.riders[group]
    st.info("Names only filter this list. Chief checks the trusted login, organisation and "
            "alias history separately for each employee. Personal notes stay hidden here.")
    ids = sorted(riders, key=lambda staff: (-len(riders[staff]), staff))
    left, right, time_col = st.columns(3)
    first = left.selectbox("Employee A", ids)
    second = right.selectbox("Employee B", [staff for staff in ids if staff != first])
    clock = time_col.time_input("Same time · IST", datetime.strptime("09:00", "%H:%M").time(), step=60)
    at = datetime.combine(datetime.fromisoformat(mira.SERVICE_DAY).date(), clock, IST)
    for col, staff in zip(st.columns(2), [first, second]):
        with col:
            st.subheader(f"{group[1]} · {staff}")
            records = [S.questions[k] for k in riders[staff]]
            exact = [q for q in records if mira.parse_timestamp(q["at"]) == at]
            choices = exact or records
            if len({mira.normalize_email(q["login"]) for q in choices}) != 1:
                st.warning("Multiple trusted logins. Choose a question in Structured mode.")
                continue
            q = dict(choices[0], at=at.isoformat(timespec="minutes"))
            banner(q)
            if not exact:
                st.caption("Exploratory time using the original trusted login")
            result = mira.answer(q, S.base)
            if (result["identity"] or {}).get("staff") != staff:
                st.warning("The login does not verify this employee at that time.")
                continue
            show_transport(q, result)


def check_shared_name(text):
    # A name in a follow-up must never silently select the preceding rider.
    words = set(re.findall(r"\w+", text.casefold()))
    matches, full = set(), set()
    for (org, name), riders in S.riders.items():
        parts = name.casefold().split()
        if parts[0] in words:
            matches.update((org, staff) for staff in riders)
            if words.issuperset(parts):
                full.update((org, staff) for staff in riders)
    matches = full or matches
    if matches:
        ids = gemini.IDENTIFIER.findall(text)
        if len(ids) != 1 or sum(staff == ids[0].upper() for _, staff in matches) != 1:
            raise gemini.QueryError("A name alone cannot verify a rider. Use Compare riders to "
                                    "find the correct staff ID, then enter the ID and time.")


def natural_query():
    st.caption("Gemini receives your question and approved response options. Keep personal data and secrets out of the prompt.")
    if not gemini.configured():
        st.warning("Gemini key missing · Structured mode remains available.")
    else:
        st.caption("Gemini configured · Access is verified on submission.")
    previous = S.get("conversation")
    if previous:
        st.info(f"Follow-up context · {previous[0]} · {previous[1]} IST")
        if st.button("Clear conversation"):
            S.pop("conversation", None)
            S.pop("interpretation", None)
            S.pop("query_text", None)
            st.rerun()
    text = st.text_area("Transport question · 14 December 2026 IST", key="query_text",
                        placeholder="Where should U00956 board at 8:45 AM?", max_chars=400)
    if st.button("Submit Query", type="primary", disabled=not gemini.configured()):
        S.pop("conversation", None)
        S.pop("interpretation", None)
        try:
            check_shared_name(text)
            with st.spinner("Interpreting and verifying…"):
                parsed = gemini.interpret(text, previous)
                _, result = gemini.verify(parsed, S.questions, S.owners, S.base)
                try:
                    sentence = gemini.narrate(parsed[2], result)
                    warning = None
                except gemini.QueryError as error:
                    sentence, warning = None, str(error)
                S.conversation = parsed[:2]
                S.interpretation = (parsed, sentence, warning)
        except gemini.QueryError as error:
            st.warning(str(error))
    if "interpretation" not in S:
        return
    parsed, sentence, warning = S.interpretation
    st.caption(f"Last Gemini interpretation · {parsed[2].title()} · {parsed[0]} · {parsed[1]} IST")
    try:
        q, result = gemini.verify(parsed, S.questions, S.owners, S.base)
    except gemini.QueryError as error:
        st.warning(str(error))
        return
    if warning:
        st.warning(warning + " Showing the verified backend result.")
    else:
        st.success("Gemini responded · Verified by Chief")
        st.text(sentence)
    banner(q)
    show_transport(q, result)
    if result["note"] and st.button("Reveal permitted note", key="natural_note"):
        st.text(result["note"]["text"])


def ask():
    st.title("Where is my shuttle?")
    mode = st.radio("Query mode", ["Structured", "Compare riders", "Natural language"], horizontal=True)
    if mode == "Compare riders":
        compare_riders()
        return
    if mode == "Natural language":
        natural_query()
        return
    st.write("Search by staff ID or name. Try **Compare riders** to see why two employees named Mira Sen can have different gates.")
    with st.container(border=True):
        left, right = st.columns([3, 1])
        key = left.selectbox("Employee and question", list(S.questions), index=list(S.questions).index(S.selected),
                             format_func=S.labels.get, key="employee")
        S.selected = key
        staff = S.owners[key]
        if staff:
            org = S.questions[key]["org"]
            name = S.names[org, staff]
            count = len(S.riders.get((org, name), {}))
            if count > 1:
                st.caption(f"{count} riders share this name in {org}. Check that {staff} is the intended employee.")
        original = S.questions[key]
        instant = mira.parse_timestamp(original["at"]).astimezone(IST)
        clock = right.time_input("Query time · IST", instant.time(), step=60, key="clock_"+key)
        at = datetime.combine(instant.date(), clock, IST)
        q = dict(original, at=at.isoformat(timespec="minutes"))
        st.write(original["text"])
        banner(q)
        if at != instant:
            st.caption("Exploratory time · Original question at " + instant.strftime("%H:%M IST"))
        if st.button("Check assignment", type="primary", width="stretch"):
            S.asked = (key, q["at"])
    if S.asked != (key, q["at"]):
        return
    result = mira.answer(q, S.base)
    staff = (result["identity"] or {}).get("staff")
    if staff != S.owners[key]:
        st.warning("The resolved identity changed at this time. Personal information is hidden.")
        return
    show_transport(q, result)
    if staff and result["note"] and st.button("Reveal permitted note", key="ask_note_"+key):
        st.text(result["note"]["text"])


def start_case(name):
    qid, table, mid, _ = EVENTS[name]
    q = S.questions[qid]
    event = source(table, q["org"], mid)
    ctx = context(None if name == REPLAY else (table, q["org"], mid))
    S.generation += 1
    S.live = dict(name=name, ctx=ctx, event=event, status=None,
                  before=transport(mira.answer(q, ctx)), after=None)


def operations():
    st.title("Live Operations")
    st.write("Apply one pilot record to an isolated snapshot. The question and time stay fixed.")
    names = list(EVENTS)
    current = S.live["name"] if "live" in S else names[0]
    name = st.selectbox("Scenario", names, index=names.index(current), key="scenario")
    restart = st.button("Reset scenario")
    if "live" not in S or name != current or restart:
        start_case(name)
    live = S.live
    qid, table, mid, action = EVENTS[name]
    q = S.questions[qid]
    banner(q)
    st.caption(f"{table.title()} · {mid} · " + ("Already present" if name == REPLAY else "Withheld at start"))
    if st.button(action, type="primary", disabled=live["status"] is not None,
                 key=f"apply_{S.generation}") and live["status"] is None:
        live["status"] = mira.apply_update(live["ctx"], table, live["event"])
        live["after"] = transport(mira.answer(q, live["ctx"]))
    status = live["status"]
    if status == "accepted":
        st.success("Accepted · Source inserted. Check the decision below for gate agreement.")
    elif status == "duplicate":
        st.info("Duplicate · Replay ignored. No new candidate was added.")
    elif status == "conflict":
        st.error("Source conflict · Same ID with a different payload. Update rejected.")
    elif status == "invalid":
        st.error("Invalid source record · Update rejected.")
    for col, stage in zip(st.columns(2), ("before", "after")):
        with col:
            st.subheader(stage.title())
            if live[stage] is not None:
                show_transport(q, live[stage])
            else:
                st.info("Apply the event to see the new decision.")
    if live["after"] == live["before"]:
        st.caption("Identity, passage and dispatch evidence are unchanged.")


def privacy():
    st.title("Privacy & Notes")
    q = S.questions[PRIVATE]
    banner(q)
    st.write("Simulate an authorized revocation at the question time. Historical source data remains intact.")
    result = mira.answer(q, S.base)
    with st.container(border=True):
        st.subheader("Personal note")
        if not S.revocation and result["note"] and result["note"]["source"] == NOTE_ID:
            left, right = st.columns(2)
            reveal = left.button("Reveal permitted note")
            if right.button("Revoke personal note", type="primary"):
                before = transport(result)
                status = mira.revoke_note(S.base, q["org"], result["identity"]["staff"], NOTE_ID, q["at"])
                S.revocation = (status, before)
                st.rerun()
            if reveal:
                st.text(result["note"]["text"])
            else:
                st.caption("Eligible · Hidden until explicitly revealed")
        elif S.revocation:
            status, before = S.revocation
            st.caption(f"Revocation result · {status}")
            if result["note"] is None and transport(result) == before:
                st.success("Note suppressed at the cutoff. Identity, passage and transport decision preserved.")
            else:
                st.error("Privacy verification incomplete. Note content withheld.")
        else:
            st.warning("The expected note is unavailable.")
    show_transport(q, result)


def measurements():
    evidence = (ROOT / "FINAL_EVIDENCE.md").read_text(encoding="utf8")
    audit = (ROOT / "LIVE_RESULTS.md").read_text(encoding="utf8")
    score = re.search(r"(\d+/\d+) for official correctness", evidence)[1]
    tests = re.search(r"Post-run tests passed (\d+/\d+)", audit)[1]
    batch = [[cell.strip() for cell in line.strip("|").split("|")]
             for line in evidence.splitlines() if re.match(r"^\| (Pilot|Rollout) \| [\d,]+/", line)]
    if [row[0] for row in batch] != ["Pilot", "Rollout"]:
        raise ValueError
    questions = sum(int(row[1].split("/")[0].replace(",", "")) for row in batch)
    missing = sum(int(row[2]) for row in batch)
    with (ROOT / "live-summary.csv").open(encoding="utf8") as file:
        values = {(r["size"], r["metric"]): float(r["median"])
                  for r in csv.DictReader(file) if r["case"] == "B"}
    live, memory = [], []
    for size, row in zip(("1000", "10000"), batch):
        def median(metric):
            return values[size, metric]
        live.append([row[0], f"{median('combined_ns')/1000:.3f} µs",
                     f"{median('file_baseline_answer_ns')/1e6:.3f} ms",
                     f"{median('file_baseline_answer_ratio'):,.0f}×"])
        memory.append([row[0], f"{median('prepared_bytes')/2**20:.3f} MiB",
                       f"{median('recipient_released_bytes')/2**20:.3f} MiB"])
    return (score, tests, f"{questions:,}", missing), batch, live, memory


def report_table(headers, rows):
    lines = [headers, ["---"] * len(headers), *rows]
    st.markdown("\n".join("| " + " | ".join(row) + " |" for row in lines))


def performance():
    st.title("Performance & Evidence")
    st.info("Historical benchmark measurements · Apple M4 Pro · Python 3.13.7 · No browser timings")
    try:
        scores, batch, live, memory = measurements()
    except (OSError, LookupError, ValueError, TypeError, csv.Error):
        st.error("Verified evidence is unavailable. Check FINAL_EVIDENCE.md, LIVE_RESULTS.md and live-summary.csv.")
        return
    for col, label, value in zip(st.columns(4), ("Correctness", "Unit tests", "Questions", "Missing"), scores):
        col.metric(label, value)
    st.subheader("Full batch runs")
    report_table(["Dataset", "Completed · score", "Baseline", "Streaming", "Streaming peak RSS"],
                 [[r[0], r[1], r[3], r[4], r[6]] for r in batch])
    st.caption("Median of ten runs including startup, preparation, all questions and output.")
    st.subheader("One cancellation and the same question")
    report_table(["Dataset", "Incremental", "File rebuild", "Paired ratio"], live)
    st.caption("Median of ten paired rebuild / incremental ratios. Fixed fixtures and warm caches limit generalization.")
    st.subheader("Python allocations")
    report_table(["Dataset", "Prepared context", "Recipient index estimate"], memory)
    st.caption("Separate tracemalloc runs estimate retained allocations. Peak RSS measures the whole process.")


def main():
    gemini.load_config(ROOT / ".env")
    st.set_page_config(page_title="Chief · Intelligent Employee Transport Assistant", layout="wide")
    st.markdown(STYLE, unsafe_allow_html=True)
    initialize()
    pages = {"Ask Chief": ask, "Live Operations": operations,
             "Privacy & Notes": privacy, "Performance & Evidence": performance}
    with st.sidebar:
        st.markdown('<div class="brand">Chief</div>', unsafe_allow_html=True)
        st.caption("Intelligent Employee Transport Assistant")
        st.divider()
        page = st.radio("Workspace", list(pages), label_visibility="collapsed", key="page")
        st.divider()
        st.button("Reset Demo", on_click=reset)
        st.caption("Starts a new simulation. Restores original fictional records, including revoked notes.")
    st.markdown('<div class="eyebrow">Chief &nbsp; / &nbsp; Pilot · 1,000 employees &nbsp; / &nbsp; Local simulation</div>',
                unsafe_allow_html=True)
    pages[page]()


if __name__ == "__main__":
    main()
