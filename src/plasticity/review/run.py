import difflib
import json
import random
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from importlib.resources import files
from string import Template

from ..llm import LLMError, Message, Request
from .material import Material, script_hash
from .report import counts, report_md
from .schemas import ADJUDICATION, FINDINGS, RECHECK

SCHEMA = "plasticity.review/1"
SEARCH = "Search the web for everything that can be checked, and prefer primary sources."
NO_SEARCH = ("You cannot search the web. Judge from what you know, calculate what can be calculated, and write "
             "\"from memory\" in `evidence` where you could not check.")


def _prompt(name, provider):
    def load(part):
        return (files("plasticity.review") / "prompts" / f"{part}.md").read_text(encoding="utf-8")

    return Template(load(name)).substitute(
        date=date.today().isoformat(), rules=load("rules").strip(), search=SEARCH if provider.can_search else NO_SEARCH)


def _tagged(**parts):
    return "\n\n".join(f"<{k}>\n{v.strip()}\n</{k}>" for k, v in parts.items() if v)


def _ask(provider, tag, parts, schema):
    return provider.complete(Request(system=_prompt(tag, provider), messages=[Message("user", parts)], schema=schema,
                                     search=provider.can_search, fetch=provider.can_search, effort="high", tag=tag))


def _usage(replies):
    costs = [r.cost_usd for r in replies]
    return {"calls": len(replies), "input_tokens": sum(r.input_tokens for r in replies),
            "output_tokens": sum(r.output_tokens for r in replies), "searches": sum(r.searches for r in replies),
            "cost_usd": round(sum(costs), 4) if None not in costs else None}


def _archive(folder):
    """Keep the audit trail of an earlier round.

    @relation(R-REV-4, scope=function)
    """
    if not (folder / "ADJUDICATION.md").exists():
        return
    n = 1
    while (folder / f"round{n}").exists():
        n += 1
    (folder / f"round{n}").mkdir()
    for name in ("ADJUDICATION.md", "review.json", "findings_A.json", "findings_B.json", "adjudication.json"):
        if (folder / name).exists():
            shutil.move(folder / name, folder / f"round{n}" / name)


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def check_coverage(verdict, ids):
    """Every finding needs exactly one verdict, and every accepted one a change. Returns the problem, or None.

    @relation(R-REV-3, scope=function)
    """
    given = [i for v in verdict["verdicts"] for i in v["findings"]]
    problems = [f"no verdict on {i}" for i in ids if i not in given]
    problems += [f"more than one verdict on {i}" for i in sorted(set(given)) if given.count(i) > 1]
    problems += ["a verdict without a finding id" for v in verdict["verdicts"] if not v["findings"]]
    problems += [f"verdict on {i}, which does not exist" for i in sorted(set(given) - set(ids))]
    solved = {i for c in verdict["changes"] for i in c["findings"]}
    problems += [f"{', '.join(v['findings'])} accepted, but no change names it" for v in verdict["verdicts"]
                 if v["verdict"] != "REJECT" and not solved & set(v["findings"])]
    if verdict["missed"] and "missed" not in solved:
        problems.append('no change names "missed", although `missed` is not empty')
    return "; ".join(problems) or None


def review(scene_file, provider, say=print, rng=None):
    """Review the last render. Writes the audit trail to review/ and returns the content of review.json.

    @relation(R-REV-1, R-REV-2, R-REV-3, scope=function)
    """
    m = Material.load(scene_file)
    brief = m.read("review/brief.md")
    if not brief:
        raise RuntimeError("review/brief.md is missing. It names the audience, the learning goals and the claims.")
    folder, private = m.project / "review", m.project / "build" / "review"
    source = m.scene_file.read_text(encoding="utf-8")
    sources, asr = m.read("review/sources.json"), m.read("review/asr.md")
    script, sheets = m.script(), m.sheets()
    before = m.read("review/ADJUDICATION.md")
    earlier = before and before + "\n\nDo not raise a rejected point again without new evidence."

    say(f"reviewing {len(m.rows)} lines with {provider.name} ({provider.model}), two reviewers at once")
    with ThreadPoolExecutor(2) as pool:
        primed = pool.submit(_ask, provider, "primed", [_tagged(
            brief=brief, sources=sources, script=script, voice_check=asr, scene_source=source,
            earlier_adjudication=earlier), *sheets], FINDINGS)
        # only what a viewer sees: no brief, no sources, no source code
        unprimed = pool.submit(_ask, provider, "unprimed", [_tagged(script=script, voice_check=asr), *sheets], FINDINGS)
        replies = [primed.result(), unprimed.result()]
    found = {"primed": replies[0].data["findings"], "unprimed": replies[1].data["findings"]}
    say(f"findings: {len(found['primed'])} primed, {len(found['unprimed'])} unprimed")

    roles = ["primed", "unprimed"]
    (rng or random.SystemRandom()).shuffle(roles)
    blind = {letter: [{"id": f"{letter}{n}", **f} for n, f in enumerate(found[role], 1)]
             for letter, role in zip("AB", roles)}
    _write(private / "key.json", dict(zip("AB", roles)))  # outside review/, so it is never published
    findings = {f["id"]: f for letter in "AB" for f in blind[letter]}

    parts = [_tagged(brief=brief, sources=sources, script=script, voice_check=asr, scene_source=source,
                     earlier_adjudication=earlier, findings_A=json.dumps(blind["A"], ensure_ascii=False, indent=1),
                     findings_B=json.dumps(blind["B"], ensure_ascii=False, indent=1)), *sheets]
    for t, picture in m.close_ups(f["time"] for f in findings.values()):
        parts += [f"The frame at {t} s:", picture]
    say("adjudicating")
    for attempt in range(2):
        reply = _ask(provider, "adjudicator", parts, ADJUDICATION)
        replies.append(reply)
        problem = check_coverage(reply.data, findings)
        if not problem:
            break
        if attempt:
            raise LLMError(f"the adjudicator did not decide on every finding: {problem}")
        parts = [*parts, f"Your last reply was incomplete: {problem}. Give the complete reply again."]
    verdict = reply.data

    _archive(folder)
    result = {"schema": SCHEMA, "date": date.today().isoformat(), "script_sha256": script_hash(m.lines),
              "backend": provider.name, "model": reply.model or provider.model, "web_search": provider.can_search,
              "counts": counts(verdict, findings),
              "status": "changes_needed" if verdict["changes"] else "passed", "usage": _usage(replies)}
    for letter in "AB":
        _write(folder / f"findings_{letter}.json", blind[letter])
    _write(folder / "adjudication.json", verdict)
    _write(folder / "review.json", result)
    _write(private / "reviewed_lines.json", m.lines)
    (folder / "ADJUDICATION.md").write_text(report_md(result, verdict, findings), encoding="utf-8")
    return result


def check_changes(reply, n):
    """Every required change needs exactly one answer. Returns the problem, or None.

    @relation(R-REV-5, scope=function)
    """
    given = sorted(c["number"] for c in reply["changes"])
    if given == list(range(1, n + 1)):
        return None
    return f"answer for each change from 1 to {n} exactly once under `changes`"


def compare(old, new):
    """Compare two scripts in order. Returns the indexes of new or moved lines, the lines that are gone from their
    place, and whether every line kept its number.

    @relation(R-REV-5, scope=function)
    """
    changed, gone, same_numbers = [], [], len(old) == len(new)
    old, new = [tuple(x) for x in old], [tuple(x) for x in new]
    for what, a, b, c, d in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if what != "equal":
            changed += range(c, d)
            gone += old[a:b]
            same_numbers = same_numbers and b - a == d - c and [x[0] for x in old[a:b]] == [x[0] for x in new[c:d]]
    return changed, gone, same_numbers


def recheck(scene_file, provider, say=print):
    """After the changes: a fresh reviewer checks that each required change was made, and what is new.

    @relation(R-REV-5, scope=function)
    """
    m = Material.load(scene_file)
    folder, private = m.project / "review", m.project / "build" / "review"
    if not (folder / "review.json").exists() or not (private / "reviewed_lines.json").exists():
        raise RuntimeError("There is no earlier review of this video on this machine. Run `plasticity review` first.")
    result = json.loads((folder / "review.json").read_text(encoding="utf-8"))
    verdict = json.loads(m.read("review/adjudication.json"))
    old = json.loads((private / "reviewed_lines.json").read_text(encoding="utf-8"))
    earlier = result.setdefault("rechecks", [])
    required = [{k: c[k] for k in ("scene", "line", "kind", "old", "new", "spoken")} for c in verdict["changes"]]
    # a serious problem that an earlier check found stays on the list until a reviewer has seen that it is solved
    required += [{"scene": f["scene"], "line": f["line"], "kind": "problem", "old": f["quote"], "new": f["fix"],
                  "spoken": None, "problem": f["issue"]}
                 for r in earlier for f in r["findings"] if f["severity"] != "minor"]
    changed, gone, same_numbers = compare(old, m.lines)
    if not changed and not gone and not required:
        raise RuntimeError("The narration did not change since the last review, and no change was required.")
    marked = [m.rows[i]["id"] for i in changed]

    # whole scenes: a change of the picture can show at any line. All of them if a scene of the list has a new name
    known = {r["scene"] for r in m.rows}
    scenes = {m.rows[i]["scene"] for i in changed} | {line[0] for line in gone} | {c["scene"] for c in required}
    if not scenes <= known:
        scenes = known
    shown = [r["id"] for r in m.rows if r["scene"] in scenes]
    during = set()
    for c in required:
        if c["kind"] in ("visual", "problem"):
            here = [r["id"] for r in m.rows if r["scene"] == c["scene"]] or shown
            during.update([c["line"]] if same_numbers and c["line"] in here else here)
    say(f"checking {len(required)} required changes and {len(marked)} changed lines with {provider.name} "
        f"({provider.model})")
    listed = json.dumps([{"number": n, **c} for n, c in enumerate(required, 1)], ensure_ascii=False, indent=1)
    parts = [_tagged(script=m.script(marked), lines_no_longer_there="\n".join(f"{x[0]}: {x[2]}" for x in gone),
                     required_changes=listed, sources=m.read("review/sources.json")), *m.sheets(shown, during)]
    replies = []
    for attempt in range(2):
        reply = _ask(provider, "recheck", parts, RECHECK)
        replies.append(reply)
        problem = check_changes(reply.data, len(required))
        if not problem:
            break
        if attempt:
            raise LLMError("the reviewer did not check every required change")
        parts = [*parts, f"Your last reply was incomplete: {problem}. Give the complete reply again."]
    findings = reply.data["findings"]
    if any(not c["done"] for c in reply.data["changes"]):
        status = "changes_needed"
    elif any(f["severity"] != "minor" for f in findings):
        status = "open_findings"
    else:
        status = "passed"
    answers = [{**a, "place": " ".join(filter(None, (c["scene"], c["line"]))), "problem": c.get("problem")}
               for a, c in zip(sorted(reply.data["changes"], key=lambda a: a["number"]), required)]
    earlier.append({"date": date.today().isoformat(), "backend": provider.name, "model": reply.model or provider.model,
                    "changed_lines": len(marked), "removed_lines": len(gone), "changes": answers, "findings": findings,
                    "usage": _usage(replies)})
    result.update(script_sha256=script_hash(m.lines), status=status)
    reviewed = {f["id"]: f for x in "AB" for f in json.loads(m.read(f"review/findings_{x}.json"))}
    _write(folder / "review.json", result)
    (folder / "ADJUDICATION.md").write_text(report_md(result, verdict, reviewed), encoding="utf-8")
    return result
