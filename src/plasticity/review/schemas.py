"""JSON Schemas of the replies. Kept to the features that all providers support."""

SEVERITY = {"type": "string", "enum": ["critical", "major", "minor"]}
TEXT = {"type": "string"}
MAYBE = {"type": ["string", "null"]}


def _object(**properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def _list(item):
    return {"type": "array", "items": item}


_FINDINGS = _list(_object(
    scene=TEXT, line=MAYBE, time={"type": "number"}, quote=TEXT, issue=TEXT,
    category={"type": "string", "enum": ["factual", "misleading", "missing", "order", "mismatch", "clarity",
                                         "attribution"]},
    severity=SEVERITY, fix=TEXT, evidence=TEXT))
FINDINGS = _object(findings=_FINDINGS)

RECHECK = _object(changes=_list(_object(number={"type": "integer"}, done={"type": "boolean"}, note=TEXT)),
                  findings=_FINDINGS)

ADJUDICATION = _object(
    verdicts=_list(_object(
        findings=_list(TEXT), verdict={"type": "string", "enum": ["ACCEPT", "ACCEPT-MODIFIED", "REJECT"]},
        severity=SEVERITY, reasoning=TEXT, evidence=TEXT)),
    missed=_list(_object(scene=TEXT, line=MAYBE, issue=TEXT, severity=SEVERITY, evidence=TEXT)),
    changes=_list(_object(
        scene=TEXT, line=MAYBE, kind={"type": "string", "enum": ["text", "visual", "sources"]},
        old=MAYBE, new=TEXT, spoken=MAYBE, findings=_list(TEXT))),
    residual_risks=_list(TEXT))
