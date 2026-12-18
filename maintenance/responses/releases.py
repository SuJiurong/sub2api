#!/usr/bin/env python3
"""Emit a matrix of official stable releases whose checks/receipts are still pending."""
import json
import os
import re
import subprocess
import sys


def pages(endpoint):
    payload = subprocess.check_output(["gh", "api", "--paginate", "--slurp", endpoint])
    return json.loads(payload)


def version(tag):
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("invalid stable tag")
    return tuple(map(int, tag[1:].split(".")))


def discover():
    manual = os.environ.get("INPUT_TAG", "")
    floor = version(os.environ.get("RELEASE_FLOOR") or "v0.2.28")
    authorized = os.environ.get("PUBLISH_ENABLED") == "true"
    receipt = "published" if authorized else "checked"
    repo = os.environ["GITHUB_REPOSITORY"]
    revision = os.environ["GITHUB_SHA"]
    existing = {entry["name"] for page in pages(f"repos/{repo}/actions/artifacts?per_page=100")
                for entry in page["artifacts"] if not entry["expired"]}
    releases = [release for page in pages("repos/Wei-Shaw/sub2api/releases?per_page=100")
                for release in page if not release["draft"] and not release["prerelease"]]
    matrix = []
    for release in releases:
        tag = release["tag_name"]
        if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
            continue
        if (manual and manual != tag) or (not manual and version(tag) < floor):
            continue
        ref = subprocess.check_output(["git", "ls-remote", "--exit-code",
            "https://github.com/Wei-Shaw/sub2api.git", f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}"], text=True)
        refs = dict(line.split()[::-1] for line in ref.splitlines())
        commit = refs.get(f"refs/tags/{tag}^{{}}", refs[f"refs/tags/{tag}"])
        if not re.fullmatch(r"[a-f0-9]{40}", commit):
            raise ValueError("invalid tag SHA")
        key = f"{tag}-{commit}-{revision}"
        if not manual and f"{receipt}-{key}" in existing:
            continue
        matrix.append({"tag": tag, "sha": commit, "key": key})
    if manual and not matrix:
        sys.exit("Manual input must identify an official published stable release")
    print(json.dumps(matrix, separators=(",", ":")))


if __name__ == "__main__":
    discover()
