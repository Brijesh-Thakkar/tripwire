"""ci-ok is the only check that main requires, so it must wait for every other job in ci.yml."""

import re

from tests.commands import REPO

WORKFLOW = (REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8")


def test_ci_ok_needs_every_other_job() -> None:
    _, _, body = WORKFLOW.partition("\njobs:\n")
    jobs = re.findall(r"^  ([\w-]+):", body, re.MULTILINE)
    needs = re.search(r"^    needs: \[(.+)\]$", body, re.MULTILINE)
    assert needs, "ci-ok must list its jobs on one line"
    assert "ci-ok" in jobs
    assert sorted(needs[1].split(", ")) == sorted(set(jobs) - {"ci-ok"})
