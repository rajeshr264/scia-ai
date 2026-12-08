# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""What produced a run: the git commit, whether the tree was dirty, and the image IDs the
cluster's pods ran at the time. Every run report records this (M4 follow-up F2)."""

import json
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def _run(cmd: list[str]) -> str | None:
    """The command's stdout, or None if it fails or is missing."""
    try:
        done = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=20,
                              check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def git_state() -> tuple[str, bool]:
    """(commit SHA or "unknown", True when the working tree has uncommitted changes)."""
    commit = (_run(["git", "rev-parse", "HEAD"]) or "unknown").strip()
    status = _run(["git", "status", "--porcelain"])
    return commit, bool(status and status.strip())


def image_ids(namespace: str = "scia") -> dict[str, str]:
    """container name -> image ID of each running pod's container in the namespace.
    {} when the cluster can't be reached (the report then says so)."""
    raw = _run(["kubectl", "get", "pods", "-n", namespace, "-o", "json"])
    if raw is None:
        return {}
    images: dict[str, set[str]] = {}
    for pod in json.loads(raw).get("items", []):
        if pod.get("status", {}).get("phase") != "Running":
            continue
        for c in pod["status"].get("containerStatuses", []):
            images.setdefault(c["name"], set()).add(c.get("imageID") or c.get("image", ""))
    # Two replicas mid-deploy can run two images: both are listed.
    return {name: ", ".join(sorted(ids)) for name, ids in sorted(images.items())}


def run_provenance(namespace: str = "scia") -> dict[str, Any]:
    """The fields every run report's "run" block carries."""
    commit, dirty = git_state()
    return {"git_commit": commit, "git_dirty": dirty, "images": image_ids(namespace)}


def provenance_line(run: dict[str, Any]) -> str:
    """One Markdown line for a report header."""
    commit = run.get("git_commit", "not recorded")
    dirty = " (dirty tree)" if run.get("git_dirty") else ""
    images = run.get("images")
    shown = ("; ".join(f"{k} `{v}`" for k, v in images.items()) if images
             else "cluster not reached")
    return f"Git commit `{commit}`{dirty}. Images: {shown}."
