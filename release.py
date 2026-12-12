import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

UPSTREAM = "Wei-Shaw/sub2api"
FORK = "SuJiurong/sub2api"
IMAGE = "sujiurong/sub2api-responses"
POLICY = "automation/responses"
BASE = "b0d97176144fddc6e860a011bb43e10397650165"
FLOOR = (0, 2, 29)
EDITION = "2"
ROOT = Path(__file__).resolve().parent
SHA = re.compile("[a-f0-9]{40}")
TAG = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")


def require(condition, message):
    if not condition:
        sys.exit(message)


def run(*args, **kwargs):
    return subprocess.check_output(args, text=True, **kwargs).strip()


def api(endpoint, *options):
    return json.loads(run("gh", "api", endpoint, *options))


def remote(repo, ref):
    result = run("git", "ls-remote", f"https://github.com/{repo}.git", ref)
    if not result:
        return None
    commit, actual = result.split()
    require(SHA.fullmatch(commit) and actual == ref, "Unexpected git ref")
    return commit


def manifest(reference):
    require(re.fullmatch(r"[a-zA-Z0-9.:-]+", reference), "Invalid registry reference")
    token = json.load(urlopen(f"https://ghcr.io/token?service=ghcr.io&scope=repository:{IMAGE}:pull"))["token"]
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json"}
    try:
        with urlopen(Request(f"https://ghcr.io/v2/{IMAGE}/manifests/{reference}", headers=headers)) as response:
            raw = response.read()
            digest = "sha256:" + hashlib.sha256(raw).hexdigest()
            require(response.headers.get("Docker-Content-Digest") == digest, "Manifest digest mismatch")
            return digest
    except HTTPError as error:
        if error.code == 404 and any(item["code"] == "MANIFEST_UNKNOWN" for item in json.load(error)["errors"]):
            return ""
        raise


def prepare():
    branch = "refs/heads/" + POLICY
    require(os.environ["GITHUB_REPOSITORY"] == FORK and os.environ["GITHUB_REF"] == branch, "Unexpected workflow ref")
    require(remote(FORK, branch) == os.environ["GITHUB_SHA"], "Stale workflow revision")
    repo = api(f"repos/{FORK}")
    require(repo["default_branch"] == POLICY and repo["parent"]["full_name"] == UPSTREAM, "Unexpected fork settings")
    main = remote(UPSTREAM, "refs/heads/main")
    require(main and SHA.fullmatch(main), "Missing upstream main")
    if remote(FORK, "refs/heads/main") != main:
        try:
            api(f"repos/{FORK}/git/refs/heads/main", "-X", "PATCH", "-f", f"sha={main}", "-F", "force=false")
        except subprocess.CalledProcessError:
            print("::warning::GITHUB_TOKEN 无法快进 fork main（官方提交含 workflow 变更时需要 workflows 权限），继续按官方 tag 发布", flush=True)
    print("main", main, "fork", remote(FORK, "refs/heads/main"), flush=True)
    manual = os.environ.get("INPUT_TAG", "")
    if manual:
        require(TAG.fullmatch(manual), "Expected stable vX.Y.Z")
        releases = [api(f"repos/{UPSTREAM}/releases/tags/{manual}")]
    else:
        pages = api(f"repos/{UPSTREAM}/releases?per_page=100", "--paginate", "--slurp")
        releases = [release for page in pages for release in page]
    pending = []
    for release in releases:
        tag = release["tag_name"]
        match = TAG.fullmatch(tag)
        if not match or tuple(map(int, match.groups())) < FLOOR or release["draft"] or release["prerelease"] or not release["published_at"]:
            continue
        pending.append((tuple(map(int, match.groups())), tag))
    require(not manual or [entry[1] for entry in pending] == [manual], "Expected official stable release at or after floor")
    for _, tag in sorted(pending):
        version = f"{tag}-responses.{EDITION}"
        source_ref = "refs/heads/patched/" + version
        existing = remote(FORK, source_ref)
        by_version = manifest(version)
        tag_ref = "refs/tags/" + tag
        upstream = remote(UPSTREAM, tag_ref + "^{}") or remote(UPSTREAM, tag_ref)
        require(upstream and SHA.fullmatch(upstream), "Missing upstream release")
        if by_version:
            require(existing and manifest("sha-" + existing) == by_version, "Published aliases or source ref disagree")
            parent = api(f"repos/{FORK}/git/commits/{existing}")["parents"]
            require([item["sha"] for item in parent] == [upstream], "Published tag moved or source ref changed")
            if not manual:
                continue
        source = replay(tag, version, upstream, main)
        require(not existing or existing == source, "Version branch differs from replay")
        if not existing:
            run("git", "-c", f"core.hooksPath={ROOT}/hooks", "push", f"https://github.com/{FORK}.git", f"{source}:{source_ref}")
        require(remote(FORK, source_ref) == source, "Version branch verification failed")
        by_sha = manifest("sha-" + source)
        require(not by_version or by_sha == by_version, "Published manifest changed")
        outputs = dict(version=version, source=source, upstream=upstream, existing=by_sha)
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            for key, value in outputs.items():
                print(f"{key}={value}", file=output)
        print(f"{tag} {upstream} → {source_ref} {source} {by_sha}", flush=True)
        break


def replay(tag, version, upstream, main):
    source_url = f"https://github.com/{UPSTREAM}.git"
    run("git", "init", "--bare", "-q", ".")
    run("git", "fetch", "--no-tags", "--quiet", source_url, f"refs/tags/{tag}:refs/tags/{tag}", main)
    require(run("git", "rev-parse", f"refs/tags/{tag}^{{commit}}") == upstream, "Tag changed during fetch")
    run("git", "merge-base", "--is-ancestor", BASE, upstream)
    run("git", "merge-base", "--is-ancestor", upstream, main)
    require(run("git", "show", f"{upstream}:backend/cmd/server/VERSION") == tag[1:], "VERSION differs from tag")
    guards = ["backend/internal/pkg/openai", "backend/internal/service/openai_client_transport.go",
              "backend/internal/service/openai_codex_transform.go", "backend/internal/service/openai_gateway_forward.go",
              "backend/internal/handler/openai_gateway_handler.go", "backend/internal/service/openai_gateway_passthrough.go",
              "backend/internal/service/openai_gateway_response_handling.go"]
    if run("git", "diff", "--name-only", BASE, upstream, "--", *guards):
        sys.exit("Responses behavior paths changed: review the official behavior before releasing; retain timing when retiring prefix.")
    run("git", "read-tree", upstream)
    for patch in ("prefix", "timing"):
        run("git", "apply", "--cached", "--check", "--whitespace=error", ROOT / "patches" / (patch + ".patch"))
        run("git", "apply", "--cached", "--whitespace=error", ROOT / "patches" / (patch + ".patch"))
    changed = run("git", "diff", "--cached", "--name-only", upstream).splitlines()
    require(changed and all(re.fullmatch(r"backend/internal/(?:service|config|handler)/[a-z0-9_]+\.go", name)
                            and not name.endswith("_test.go") for name in changed), "Unexpected patch paths")
    run("git", "diff", "--cached", "--check", upstream)
    tree = run("git", "write-tree")
    date = run("git", "show", "-s", "--format=%cI", upstream)
    env = dict(os.environ)
    for role in ("AUTHOR", "COMMITTER"):
        env.update({f"GIT_{role}_NAME": "Sub2API Responses", f"GIT_{role}_EMAIL": "41898282+github-actions[bot]@users.noreply.github.com", f"GIT_{role}_DATE": date})
    return run("git", "commit-tree", tree, "-p", upstream, "-m", f"适配 {version} 的 Responses 前缀与分段计时", env=env)


if __name__ == "__main__":
    if sys.argv[1:] == ["prepare"]:
        prepare()
    elif len(sys.argv) == 3 and sys.argv[1] == "manifest":
        print(manifest(sys.argv[2]))
    else:
        sys.exit("Expected prepare or manifest REF")
