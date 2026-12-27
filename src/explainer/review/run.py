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
from .schemas import ADJUDICATION, FINDINGS

SCHEMA = "explainer.review/1"
SEARCH = "Search the web for everything that can be checked, and prefer primary sources."
NO_SEARCH = ("You cannot search the web. Judge from what you know, calculate what can be calculated, and write "
             "\"from memory\" in `evidence` where you could not check.")


def _prompt(name, provider):
    def load(part):
        return (files("explainer.review") / "prompts" / f"{part}.md").read_text(encoding="utf-8")

    return Template(load(name)).substitute(
        date=date.today().isoformat(), rules=load("rules").strip(), search=SEARCH if provider.can_search else NO_SEARCH)


def _tagged(**parts):
    return "\n\n".join(f"<{k}>\n{v.strip()}\n</{k}>" for k, v in parts.items() if v)


def _ask(provider, tag, parts, schema):
    return provider.complete(Request(system=_prompt(tag, provider), messages=[Message("user", parts)], schema=schema,
                                     search=provider.can_search, effort="high", tag=tag))


def _usage(replies):
    costs = [r.cost_usd for r in replies]
    return {"calls": len(replies), "input_tokens": sum(r.input_tokens for r in replies),
            "output_tokens": sum(r.output_tokens for r in replies), "searches": sum(r.searches for r in replies),
            "cost_usd": round(sum(costs), 4) if None not in costs else None}


def _archive(folder):
    """Keep the audit trail of an earlier round."""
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
    """Every finding needs exactly one verdict. Returns the problem, or None."""
    given = [i for v in verdict["verdicts"] for i in v["findings"]]
    problems = [f"no verdict on {i}" for i in ids if i not in given]
    problems += [f"more than one verdict on {i}" for i in sorted(set(given)) if given.count(i) > 1]
    problems += ["a verdict without a finding id" for v in verdict["verdicts"] if not v["findings"]]
    problems += [f"verdict on {i}, which does not exist" for i in sorted(set(given) - set(ids))]
    return "; ".join(problems) or None


def review(scene_file, provider, say=print, rng=None):
    """Review the last render. Writes the audit trail to review/ and returns the content of review.json."""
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


def recheck(scene_file, provider, say=print):
    """After the changes: a fresh reviewer who knows nothing checks only the lines that are new."""
    m = Material.load(scene_file)
    folder, private = m.project / "review", m.project / "build" / "review"
    if not (folder / "review.json").exists() or not (private / "reviewed_lines.json").exists():
        raise RuntimeError("There is no earlier review of this video on this machine. Run `explainer review` first.")
    result = json.loads((folder / "review.json").read_text(encoding="utf-8"))
    old = json.loads((private / "reviewed_lines.json").read_text(encoding="utf-8"))
    changed = [r["id"] for r, line in zip(m.rows, m.lines) if line not in old]
    if script_hash(m.lines) == script_hash(old):
        raise RuntimeError("The narration did not change since the last review.")
    findings, usage = [], None
    if changed:  # else lines were only removed or moved
        say(f"checking {len(changed)} changed lines with {provider.name} ({provider.model})")
        reply = _ask(provider, "recheck", [_tagged(script=m.script(changed)), *m.sheets(changed)], FINDINGS)
        findings, usage = [{"id": f"R{n}", **f} for n, f in enumerate(reply.data["findings"], 1)], _usage([reply])
    serious = [f for f in findings if f["severity"] != "minor"]
    result.update(script_sha256=script_hash(m.lines), status="open_findings" if serious else "passed", recheck={
        "date": date.today().isoformat(), "backend": provider.name, "model": provider.model,
        "changed_lines": len(changed), "findings": findings, "usage": usage})
    verdict = json.loads(m.read("review/adjudication.json"))
    reviewed = {f["id"]: f for x in "AB" for f in json.loads(m.read(f"review/findings_{x}.json"))}
    _write(folder / "review.json", result)
    (folder / "ADJUDICATION.md").write_text(report_md(result, verdict, reviewed), encoding="utf-8")
    return result
