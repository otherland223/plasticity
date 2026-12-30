"""ADJUDICATION.md: the part of the audit trail that people read. Published with the video."""

DECISION = {"ACCEPT": "accepted", "ACCEPT-MODIFIED": "accepted, with another repair", "REJECT": "rejected"}
STATUS = {"passed": "No open changes after a review by AI.",
          "changes_needed": "Changes are needed. They are listed below.",
          "open_findings": "The last check found serious problems. They are listed at the end."}


def counts(verdict, findings):
    n = {"ACCEPT": 0, "ACCEPT-MODIFIED": 0, "REJECT": 0}
    for v in verdict["verdicts"]:
        n[v["verdict"]] += len(v["findings"])
    return {"findings": len(findings), "accepted": n["ACCEPT"], "modified": n["ACCEPT-MODIFIED"],
            "rejected": n["REJECT"], "missed_by_both": len(verdict["missed"])}


def _line(text):
    return " ".join(str(text).split()).replace("<", "&lt;")


def _place(f):
    return f"{f['scene']} {f['line'] or ''}".strip()


def _change(n, c):
    head = f"{n}. **{c['scene']}{' ' + c['line'] if c['line'] else ''}** ({c['kind']}; {', '.join(c['findings'])})"
    lines = [head]
    if c["kind"] == "text" and c["old"]:
        lines.append(f"   - old: {_line(c['old'])}")
    lines.append(f"   - new: {_line(c['new'])}")
    if c["spoken"]:
        lines.append(f"   - voice: {_line(c['spoken'])}")
    return "\n".join(lines)


def report_md(result, verdict, findings):
    """@relation(R-REV-4, scope=function)"""
    c = result["counts"]
    out = ["# Fact review", "",
           f"**{STATUS[result['status']]}**", "",
           "Two AI reviewers looked for errors independently. One knew the brief, the other saw only what a viewer "
           "sees. A third AI decided on each finding. It was not told which reviewer a finding came from, but the "
           "words of a finding can give it away.", "",
           f"- {c['findings']} findings: {c['accepted']} accepted, {c['modified']} accepted with another repair, "
           f"{c['rejected']} rejected. {c['missed_by_both']} more problems found by the adjudicator.",
           f"- {result['date']}, {result['model']} ({result['backend']}), "
           + ("with web search." if result["web_search"] else "**without web search: facts come from memory.**"),
           "- No human expert is part of this process. Errors can remain.", "",
           "## Findings", ""]
    for v in verdict["verdicts"]:
        first = findings[v["findings"][0]]
        out += [f"### {', '.join(v['findings'])}: {_place(first)}", "",
                f"> {_line(first['quote'])}", "",
                f"**Problem ({v['severity']}).** {_line(first['issue'])}", "",
                f"**Decision: {DECISION[v['verdict']]}.** {_line(v['reasoning'])}", "",
                f"**Evidence.** {_line(v['evidence'])}", ""]
    if not verdict["verdicts"]:
        out.append("The reviewers found nothing.")
    if verdict["missed"]:
        out += ["", "## Missed by both reviewers", ""]
        out += [f"- **{_place(x)}** ({x['severity']}): {_line(x['issue'])} Evidence: {_line(x['evidence'])}"
                for x in verdict["missed"]]
    if verdict["changes"]:
        out += ["", "## Changes", ""] + [_change(n, x) for n, x in enumerate(verdict["changes"], 1)]
    if verdict["residual_risks"]:
        out += ["", "## Not settled", ""] + [f"- {_line(x)}" for x in verdict["residual_risks"]]
    for n, r in enumerate(result.get("rechecks", []), 1):
        done = sum(c["done"] for c in r["changes"])
        out += ["", f"## Check {n} after the changes", "",
                f"{r['date']}, {r['model']}: a new reviewer confirmed {done} of {len(r['changes'])} required changes, "
                f"and looked at {r['changed_lines']} lines that were new or moved.", ""]
        out += [f"- {c['number']}, {c['place']}{', from an earlier check' if c['problem'] else ''}: "
                f"{'confirmed' if c['done'] else '**not confirmed**'}. {_line(c['note'])}" for c in r["changes"]]
        out += ["", "New findings:" if r["findings"] else "It found no new problem.", ""]
        out += [f"- **{_place(f)}** ({f['severity']}): {_line(f['issue'])} Suggested: {_line(f['fix'])}"
                for f in r["findings"]]
    return "\n".join(out).rstrip() + "\n"
