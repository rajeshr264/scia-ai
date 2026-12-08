"""M4 follow-up F2: every run report records its git commit and image IDs."""

import json
import subprocess

from scia import provenance


def fake_run(outputs):
    def run(cmd, **_kwargs):
        out = outputs.get(cmd[0] + " " + cmd[1])
        if out is None:
            return subprocess.CompletedProcess(cmd, 1, "", "")
        return subprocess.CompletedProcess(cmd, 0, out, "")
    return run


PODS = {"items": [
    {"status": {"phase": "Running", "containerStatuses": [
        {"name": "scia-web", "imageID": "sha256:aaa"}]}},
    {"status": {"phase": "Running", "containerStatuses": [
        {"name": "scia-web", "imageID": "sha256:bbb"}]}},
    {"status": {"phase": "Succeeded", "containerStatuses": [
        {"name": "build-db", "imageID": "sha256:ccc"}]}},
]}


def test_run_provenance_records_commit_dirty_and_images(monkeypatch):
    monkeypatch.setattr(subprocess, "run", fake_run({
        "git rev-parse": "abc123\n", "git status": " M x.py\n",
        "kubectl get": json.dumps(PODS)}))
    got = provenance.run_provenance()
    assert got == {"git_commit": "abc123", "git_dirty": True,
                   "images": {"scia-web": "sha256:aaa, sha256:bbb"}}


def test_without_git_or_cluster_the_report_says_so(monkeypatch):
    monkeypatch.setattr(subprocess, "run", fake_run({}))
    got = provenance.run_provenance()
    assert got == {"git_commit": "unknown", "git_dirty": False, "images": {}}
    assert provenance.provenance_line(got) == (
        "Git commit `unknown`. Images: cluster not reached.")


def test_a_missing_binary_is_not_an_error(monkeypatch):
    def boom(*_a, **_k):
        raise FileNotFoundError("kubectl")
    monkeypatch.setattr(subprocess, "run", boom)
    assert provenance.image_ids() == {}


def test_provenance_line_names_commit_and_each_image():
    line = provenance.provenance_line({"git_commit": "abc", "git_dirty": False,
                                       "images": {"scia-web": "sha256:aaa"}})
    assert line == "Git commit `abc`. Images: scia-web `sha256:aaa`."
