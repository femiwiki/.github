#!/usr/bin/env python3
"""Print the values bump.yaml renders from: the tools, every workflow or wikven
config in the organization that pins one, and every workflow that pins a
reusable workflow of this repository.
GitHub is reached through `gh`, which takes its token from GH_TOKEN."""

import json
import os
import re
import subprocess
import sys

OWNER = os.environ.get("GITHUB_REPOSITORY_OWNER", "femiwiki")


def version_input(action: str, lead: str = "") -> str:
    """The action's step down to its version: input, and lead, which the pin
    keeps in front of the version. A version that is an expression is not a pin."""
    return (
        rf"(uses: {re.escape(action)}@[^\n]*\n[ \t]+with:\n"
        r"(?:[ \t]+[a-z-]+:[^\n]*\n)*?[ \t]+version:[ \t]*"
        rf"{re.escape(lead)})(\d[^\s#]*)"
    )


# uses: what shows a workflow installs the tool. pattern: the pinned version
# as group 2, right after group 1; updatecli matches it with Go's regexp, which
# reads it the same as Python's. repository: where the releases are, tagged
# "<prefix><version>".
TOOLS = {
    "biome": {
        "uses": r"uses: biomejs/setup-biome@",
        "pattern": version_input("biomejs/setup-biome"),
        "repository": "biomejs/biome",
        "prefix": "@biomejs/biome@",
    },
    "golangci-lint": {
        "uses": r"uses: golangci/golangci-lint-action@",
        "pattern": version_input("golangci/golangci-lint-action", "v"),
        "repository": "golangci/golangci-lint",
        "prefix": "v",
    },
    # shared-lint.yml keeps it in an env var, for its cache key; other workflows
    # pin it in the action's version input.
    "rumdl": {
        "uses": r"uses: rvben/rumdl@",
        "pattern": r"(RUMDL_VERSION: |" + version_input("rvben/rumdl")[1:],
        "repository": "rvben/rumdl",
        "prefix": "v",
    },
    "yamllint": {
        "uses": r"\byamllint==",
        "pattern": r"(--spec yamllint==)([^\s]+)",
        "repository": "adrienverge/yamllint",
        "prefix": "v",
    },
    # Installed with Composer from a composer.json the workflow writes.
    "php_codesniffer": {
        "uses": r'"squizlabs/php_codesniffer":',
        "pattern": r'("squizlabs/php_codesniffer": ")([^"]+)',
        "repository": "PHPCSStandards/PHP_CodeSniffer",
        "prefix": "",
    },
    "slevomat-coding-standard": {
        "uses": r'"slevomat/coding-standard":',
        "pattern": r'("slevomat/coding-standard": ")([^"]+)',
        "repository": "slevomat/coding-standard",
        "prefix": "",
    },
    # Installed by shivammathur/setup-php's tools: input.
    "parallel-lint": {
        "uses": r"tools:[^\n]*\bparallel-lint\b",
        "pattern": r"(tools:[^\n]*\bparallel-lint:)([^\s,]+)",
        "repository": "php-parallel-lint/PHP-Parallel-Lint",
        "prefix": "v",
    },
    # A skin a wikven config (.wikven.yaml) builds from a git tag.
    "Citizen": {
        "uses": r"mediawiki-skins-Citizen",
        "pattern": r"(/mediawiki-skins-Citizen(?:\.git)?\n[ \t]+reference:[ \t]*v)(\d[^\s#]*)",
        "repository": "StarCitizenTools/mediawiki-skins-Citizen",
        "prefix": "v",
    },
}


# A call of one of this repository's reusable workflows, pinned to a commit; the
# commit is group 2. A branch or tag ref is left alone.
SHARED = rf"(uses: {OWNER}/\.github/\.github/workflows/[^@\s]+@)([0-9a-f]{{40}})\b"


def gh(*args: str) -> str:
    return subprocess.run(
        ["gh", *args], check=True, capture_output=True, text=True
    ).stdout


targets = []
pins = []
repos = gh(
    "repo",
    "list",
    OWNER,
    "--no-archived",
    "--source",
    "--limit",
    "1000",
    "--json",
    "name,defaultBranchRef",
)
for repo in json.loads(repos):
    if not repo["defaultBranchRef"]:
        continue  # empty repository
    name, branch = repo["name"], repo["defaultBranchRef"]["name"]
    tree = json.loads(gh("api", f"repos/{OWNER}/{name}/git/trees/{branch}?recursive=1"))
    if tree["truncated"]:
        print(
            f"::warning::{name} has more files than one tree listing holds; some pins may be missed",
            file=sys.stderr,
        )
    files = [
        f["path"]
        for f in tree["tree"]
        if f["type"] == "blob"
        and (
            re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", f["path"])
            or re.fullmatch(r"(?:.+/)?\.wikven\.ya?ml", f["path"])
        )
    ]
    paths = {tool: [] for tool in TOOLS}
    pinned = {}
    for path in files:
        raw = gh(
            "api",
            f"repos/{OWNER}/{name}/contents/{path}?ref={branch}",
            "-H",
            "Accept: application/vnd.github.raw",
        )
        if shas := {m[1] for m in re.findall(SHARED, raw)}:
            pinned[path] = shas
        for tool, spec in TOOLS.items():
            if re.search(spec["pattern"], raw):
                paths[tool].append(path)
            elif re.search(spec["uses"], raw):
                print(
                    f"::warning::{name}/{path} installs {tool} with no pinned version to bump",
                    file=sys.stderr,
                )
    targets += [
        {"tool": t, "repo": name, "branch": branch, "paths": p}
        for t, p in paths.items()
        if p
    ]
    if pinned:
        pins.append(
            {
                "repo": name,
                "branch": branch,
                "paths": list(pinned),
                "shas": sorted(set().union(*pinned.values())),
            }
        )

json.dump(
    {
        "owner": OWNER,
        "tools": TOOLS,
        "targets": targets,
        "shared": {"pattern": SHARED},
        "pins": pins,
    },
    sys.stdout,
    indent=2,
)
