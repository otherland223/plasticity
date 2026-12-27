"""ADJUDICATION.md: the part of the audit trail that people read. Published with the video."""

STATUS = {"passed": "Passed. No open changes.",
          "changes_needed": "Changes are needed. They are listed below.",
          "open_findings": "The check after the changes found serious problems. They are listed at the end."}


def counts(verdict, findings):
    n = {"ACCEPT": 0, "ACCEPT-MODIFIED": 0, "REJECT": 0}
    for v in verdict["verdicts"]:
        n[v["verdict"]] += len(v["findings"])
    return {"findings": len(findings), "accepted": n["ACCEPT"], "modified": n["ACCEPT-MODIFIED"],
            "rejected": n["REJECT"], "missed_by_both": len(verdict["missed"])}


def _cell(text):
    return " ".join(str(text).split()).replace("|", "\\|").replace("<", "&lt;")


def _place(f):
    return f"{f['scene']} {f['line'] or ''}".strip()


def _change(n, c):
    head = f"{n}. **{c['scene']}{' ' + c['line'] if c['line'] else ''}** ({c['kind']}; {', '.join(c['findings'])})"
    lines = [head]
    if c["kind"] == "text" and c["old"]:
        lines.append(f"   - old: {_cell(c['old'])}")
    lines.append(f"   - new: {_cell(c['new'])}")
    if c["spoken"]:
        lines.append(f"   - voice: {_cell(c['spoken'])}")
    return "\n".join(lines)


def report_md(result, verdict, findings):
    c = result["counts"]
    out = ["# Fact review", "",
           f"**{STATUS[result['status']]}**", "",
           "Two AI reviewers looked for errors independently. One knew the brief, the other saw only what a viewer "
           "sees. A third AI decided on each finding without knowing which reviewer it came from.", "",
           f"- {c['findings']} findings: {c['accepted']} accepted, {c['modified']} accepted with another fix, "
           f"{c['rejected']} rejected. {c['missed_by_both']} more problems found by the adjudicator.",
           f"- {result['date']}, {result['model']} ({result['backend']}), "
           + ("with web search." if result["web_search"] else "**without web search: facts come from memory.**"),
           "- No human expert is part of this process. Errors can remain.", "",
           "## Verdicts", ""]
    if verdict["verdicts"]:
        out += ["| Finding | Where | Problem | Verdict | Why | Evidence |", "|---|---|---|---|---|---|"]
        for v in verdict["verdicts"]:
            first = findings[v["findings"][0]]
            out.append("| " + " | ".join(_cell(x) for x in (
                ", ".join(v["findings"]), _place(first), f"({v['severity']}) “{first['quote']}”: {first['issue']}",
                v["verdict"], v["reasoning"], v["evidence"])) + " |")
    else:
        out.append("The reviewers found nothing.")
    if verdict["missed"]:
        out += ["", "## Missed by both reviewers", ""]
        out += [f"- **{_place(x)}** ({x['severity']}): {_cell(x['issue'])} Evidence: {_cell(x['evidence'])}"
                for x in verdict["missed"]]
    if verdict["changes"]:
        out += ["", "## Changes", ""] + [_change(n, x) for n, x in enumerate(verdict["changes"], 1)]
    if verdict["residual_risks"]:
        out += ["", "## Not settled", ""] + [f"- {_cell(x)}" for x in verdict["residual_risks"]]
    if "recheck" in result:
        r = result["recheck"]
        out += ["", "## Check after the changes", "",
                f"{r['date']}, {r['model']}: a new reviewer checked the {r['changed_lines']} changed lines.", ""]
        out += [f"- **{_place(f)}** ({f['severity']}): {_cell(f['issue'])} Suggested: {_cell(f['fix'])}"
                for f in r["findings"]] or ["It found nothing."]
    return "\n".join(out) + "\n"
