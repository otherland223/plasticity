"""Adversarial fact review: two independent reviewers, then a blind adjudicator.

The primed reviewer knows the brief. The unprimed one sees only what a viewer sees. They are wrong in
different ways. The adjudicator does not know which finding came from whom.
"""

from .run import recheck, review  # noqa: F401
