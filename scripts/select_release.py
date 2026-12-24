"""Select a stable upstream WebUI tag without executing repository code."""
import os
from pathlib import Path
import re
import subprocess

pattern = re.compile(r"TS-(\d+)\.(\d+)\.(\d+)")
base = Path("BASE_VERSION").read_text().strip()
baseline = tuple(map(int, base.split(".")))
requested = os.environ.get("REQUESTED_TAG", "").strip()
refs = subprocess.check_output(
    ["git", "ls-remote", "--tags", "--refs", "https://github.com/truenas/webui.git"],
    text=True,
)
tags = {}
for line in refs.splitlines():
    tag = line.split("refs/tags/", 1)[-1]
    match = pattern.fullmatch(tag)
    if match:
        tags[tag] = tuple(map(int, match.groups()))
if not tags:
    raise SystemExit("No stable upstream tags found")
if requested:
    if requested not in tags:
        raise SystemExit("Requested tag is not an existing stable upstream release")
    selected = requested
elif os.environ.get("GITHUB_EVENT_NAME") == "push":
    selected = "TS-" + base
    if selected not in tags:
        raise SystemExit("Baseline tag does not exist")
else:
    selected = max(tags, key=tags.get)
newer = tags[selected] > baseline
should_build = newer or os.environ.get("GITHUB_EVENT_NAME") in ("workflow_dispatch", "push")
with open(os.environ["GITHUB_OUTPUT"], "a") as output:
    output.write(f"tag={selected}\nnewer={str(newer).lower()}\nbuild={str(should_build).lower()}\n")
print(f"Selected {selected}; baseline {base}; newer={newer}")
