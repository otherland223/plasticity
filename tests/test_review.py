"""The M2 test: a full review with recorded replies."""

import json
import random
import shutil

import pytest

from explainer.bundle import build_bundle, validate_bundle
from explainer.llm import Image, LLMError
from explainer.llm.base import Reply
from explainer.llm.replay import ReplayProvider
from explainer.review import recheck, review
from explainer.review.run import check_coverage

pytestmark = pytest.mark.render


def finding(issue, severity="major", line="L07"):
    return {"scene": "S02_Counting", "line": line, "time": 32.0, "quote": "at most twenty", "issue": issue,
            "category": "factual", "severity": severity, "fix": "f", "evidence": "e"}


def verdicts(*groups, changes=(), missed=()):
    return {"verdicts": [{"findings": list(ids), "verdict": v, "severity": "major", "reasoning": "r", "evidence": "e"}
                         for ids, v in groups], "changes": list(changes), "missed": list(missed), "residual_risks": []}


CHANGE = {"scene": "S02_Counting", "line": "L07", "kind": "text", "old": "old | text", "new": "new text",
          "spoken": None, "findings": ["A1"]}


@pytest.fixture
def project(result, tmp_path):
    """A copy of the rendered example, so that each test has its own audit trail."""
    source, copy = result["out"].parent, tmp_path / "p"
    (copy / "build").mkdir(parents=True)
    for name in ("video.py", "video.mp4", "build/render.json", "build/narration.jsonl", "build/chapters.json"):
        shutil.copy(source / name, copy / name)
    shutil.copytree(source / "build" / "scenes", copy / "build" / "scenes")
    (copy / "review").mkdir()
    for name in ("brief.md", "sources.json"):
        shutil.copy(source / "review" / name, copy / "review" / name)
    return copy


def replies(folder, **data):
    folder.mkdir(exist_ok=True)
    for tag, value in data.items():
        reply = Reply("", data=value, model="m", cost_usd=0.1)
        (folder / f"{tag.replace('_', '-')}.json").write_text(json.dumps(reply.__dict__))
    return ReplayProvider(folder)


def words(request):
    return request.system + "\n".join(p for p in request.messages[0].parts if isinstance(p, str))


def run(project, tmp_path, rng=None, **data):
    data = {"primed": {"findings": [finding("from the primed one")]},
            "unprimed": {"findings": [finding("from the other one"), finding("small", "minor")]},
            "adjudicator": verdicts((["A1", "B1"], "ACCEPT"), (["A2" if rng else "B2"], "REJECT"), changes=[CHANGE]),
            **data}
    provider = replies(tmp_path / "replies", **data)
    return review(project / "video.py", provider, say=lambda s: None, rng=rng), provider


class Keep(random.Random):
    def shuffle(self, x):
        pass


class Swap(random.Random):
    def shuffle(self, x):
        x.reverse()


def test_audit_trail(project, tmp_path):
    r, _ = run(project, tmp_path, Swap())
    assert r["status"] == "changes_needed" and r["web_search"] and r["usage"]["cost_usd"] == 0.3
    assert r["counts"] == {"findings": 3, "accepted": 2, "modified": 0, "rejected": 1, "missed_by_both": 0}
    assert json.loads((project / "review/review.json").read_text()) == r
    text = (project / "review/ADJUDICATION.md").read_text()
    assert "| A1, B1 | S02_Counting L07 |" in text and "old \\| text" in text
    assert [f["id"] for f in json.loads((project / "review/findings_A.json").read_text())] == ["A1", "A2"]


def test_the_unprimed_reviewer_sees_only_what_a_viewer_sees(project, tmp_path):
    _, provider = run(project, tmp_path, Swap())
    seen = {r.tag: words(r) for r in provider.requests}
    secrets = ["Learning goals", "<brief>", "Made up for this video", "class S01_Halving", "<sources>"]
    assert not [s for s in secrets if s in seen["unprimed"]]
    assert all(s in seen["primed"] for s in secrets)
    assert "L07 [" in seen["unprimed"]
    unprimed = next(r for r in provider.requests if r.tag == "unprimed")
    pictures = [p for p in unprimed.messages[0].parts if isinstance(p, Image)]
    assert len(pictures) == 2  # eight lines, six frames to a picture


@pytest.mark.parametrize("rng, first", [(Keep(), "primed"), (Swap(), "unprimed")])
def test_the_adjudicator_is_blind(project, tmp_path, rng, first):
    data = {} if first == "unprimed" else {"adjudicator": verdicts((["A1", "B1", "B2"], "REJECT"))}
    _, provider = run(project, tmp_path, rng, **data)
    seen = next(words(r) for r in provider.requests if r.tag == "adjudicator").lower()
    for word in ("primed", "newcomer who", "knew the brief"):
        assert word not in seen.replace("from the primed one", "")
    assert json.loads((project / "build/review/key.json").read_text())["A"] == first
    published = "".join(p.read_text().lower() for p in (project / "review").iterdir() if p.is_file())
    assert "unprimed" not in published


def test_incomplete_adjudication_is_sent_back_once(project, tmp_path):
    whole = verdicts((["A1", "B1"], "REJECT"), (["A2"], "REJECT"))
    r, provider = run(project, tmp_path, Swap(), adjudicator=verdicts((["A1"], "REJECT")), adjudicator_2=whole)
    assert r["status"] == "passed"
    assert "no verdict on A2; no verdict on B1" in words(provider.requests[-1])
    with pytest.raises(LLMError, match="did not decide"):
        run(project, tmp_path, Swap(), adjudicator_2=verdicts(), adjudicator=verdicts())


def test_coverage():
    problem = check_coverage(verdicts((["A1", "A1"], "ACCEPT"), (["X9"], "REJECT"), ([], "REJECT")), ["A1"])
    assert problem == "more than one verdict on A1; a verdict without a finding id; verdict on X9, which does not exist"


def test_no_findings(project, tmp_path):
    r, _ = run(project, tmp_path, primed={"findings": []}, unprimed={"findings": []}, adjudicator=verdicts())
    assert r["status"] == "passed" and "found nothing" in (project / "review/ADJUDICATION.md").read_text()


def test_needs_a_brief(project, tmp_path):
    (project / "review/brief.md").unlink()
    with pytest.raises(RuntimeError, match="brief.md is missing"):
        run(project, tmp_path)


def test_second_round_archives_the_first(project, tmp_path):
    run(project, tmp_path, Swap())
    first = (project / "review/ADJUDICATION.md").read_text()
    _, provider = run(project, tmp_path, Swap())
    assert (project / "review/round1/ADJUDICATION.md").read_text() == first
    seen = {r.tag: words(r) for r in provider.requests}
    assert "Do not raise a rejected point again" in seen["primed"]
    assert "Fact review" not in seen["unprimed"]


def test_recheck_and_bundle(project, tmp_path):
    video = project / "video.py"
    run(project, tmp_path, Swap())
    _, warnings = build_bundle(video)
    assert "the fact review did not pass (changes_needed)" in warnings
    with pytest.raises(RuntimeError, match="did not change"):
        recheck(video, replies(tmp_path / "r2"))

    log = project / "build/narration.jsonl"  # stands for: the author changes a line and renders again
    log.write_text(log.read_text().replace("Found in four looks", "Found in just four looks"))
    _, warnings = build_bundle(video)
    assert any("changed since the fact review" in w for w in warnings)

    provider = replies(tmp_path / "r2", recheck={"findings": [finding("still wrong", line="L05")]})
    assert recheck(video, provider, say=lambda s: None)["status"] == "open_findings"
    assert "L05 CHANGED [" in words(provider.requests[0]) and words(provider.requests[0]).count(" CHANGED [") == 1

    provider = replies(tmp_path / "r2", recheck={"findings": [finding("a detail", "minor", "L05")]})
    assert recheck(video, provider, say=lambda s: None)["status"] == "passed"
    assert "a detail" in (project / "review/ADJUDICATION.md").read_text()
    folder, warnings = build_bundle(video)
    assert warnings == [] and validate_bundle(folder) == []
    names = {p.name for p in folder.rglob("*")}
    assert {"review.json", "adjudication.md"} <= names
    assert not names & {"key.json", "reviewed_lines.json", "findings_A.json"}
