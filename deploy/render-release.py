#!/usr/bin/env python3
"""Render the release files for the `main` branch and check them.

    deploy/render-release.py --out DIR --image NAME=REF [--image NAME=REF ...]

Copies deploy/ (compose.yml, .env.example, README.md, any other files) to DIR, replaces each
``@@IMAGE:NAME@@`` in compose.yml with REF (``registry/name:tag@sha256:digest``) and checks the
result the way NexusOS does before it deploys a release
(nexus_core.apps.lifecycle.release_problems):

* every service image is pinned by digest, no service builds
* no Docker socket mount, no privileged service
* no writable bind mount into the release directory (data belongs in named volumes)
* ``docker compose config`` accepts it with the variables of .env.example

Standard library only; needs ``docker compose`` for the last check.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DEPLOY = Path(__file__).resolve().parent
RELEASE_FILES = ("compose.yml", ".env.example", "README.md")
TOOLING = ("render-release.py", "nexusos.yml", "__pycache__")  # never part of the release
DIGEST_RE = re.compile(r"^[a-z0-9][a-z0-9._/:-]*@sha256:[0-9a-f]{64}$")
PLACEHOLDER_RE = re.compile(r"@@IMAGE:([A-Za-z0-9_-]+)@@")


def problems(config: dict, release_dir: Path) -> list[str]:
    out = []
    release_dir = release_dir.resolve()
    for name, svc in sorted((config.get("services") or {}).items()):
        if svc.get("build"):
            out.append(f"{name}: builds an image")
        image = str(svc.get("image") or "")
        if not DIGEST_RE.match(image):
            out.append(f"{name}: image {image or '(none)'} is not pinned by digest")
        if svc.get("privileged"):
            out.append(f"{name}: runs privileged")
        for vol in svc.get("volumes") or []:
            if not isinstance(vol, dict) or vol.get("type") != "bind":
                continue
            source = str(vol.get("source") or "")
            if source.endswith("/docker.sock"):
                out.append(f"{name}: mounts the Docker socket")
            elif not vol.get("read_only") and Path(source).resolve().is_relative_to(release_dir):
                out.append(f"{name}: writes into the release directory ({source})")
    return out


def dummy_env(example: Path, target: Path) -> None:
    """.env.example with every empty value filled, so required variables resolve."""
    lines = []
    for line in example.read_text().splitlines():
        if re.match(r"^[A-Z_][A-Z0-9_]*=$", line):
            line += "x" * 32
        lines.append(line)
    target.write_text("\n".join(lines) + "\n")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--image", action="append", default=[], metavar="NAME=REF")
    args = parser.parse_args(argv)

    images = dict(item.split("=", 1) for item in args.image)
    out = args.out.resolve()
    if out.exists() and any(out.iterdir()):
        print(f"{out} is not empty", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    for name in RELEASE_FILES:
        shutil.copy2(DEPLOY / name, out / name)
    # Every other file in deploy/ (config/, helper scripts) is released as it is.
    for src in sorted(DEPLOY.iterdir()):
        if src.name in RELEASE_FILES or src.name in TOOLING:
            continue
        if src.is_dir():
            shutil.copytree(src, out / src.name)
        else:
            shutil.copy2(src, out / src.name)
    if not (out / "LICENSE").exists() and (DEPLOY.parent / "LICENSE").is_file():
        shutil.copy2(DEPLOY.parent / "LICENSE", out / "LICENSE")

    compose = out / "compose.yml"
    text = compose.read_text()
    missing = sorted(set(PLACEHOLDER_RE.findall(text)) - set(images))
    if missing:
        print(f"no --image given for: {', '.join(missing)}", file=sys.stderr)
        return 2
    compose.write_text(PLACEHOLDER_RE.sub(lambda m: images[m.group(1)], text))

    with tempfile.TemporaryDirectory() as tmp:
        env = Path(tmp) / ".env"
        dummy_env(out / ".env.example", env)
        result = subprocess.run(
            ["docker", "compose", "-p", "release-check", "-f", str(compose), "--env-file", str(env),
             "config", "--format", "json"],
            capture_output=True, text=True, check=False,
        )
    if result.returncode != 0:
        print(result.stderr.strip(), file=sys.stderr)
        return 1
    found = problems(json.loads(result.stdout), out)
    for problem in found:
        print(f"release check: {problem}", file=sys.stderr)
    if found:
        return 1
    print(f"release files in {out}: " + ", ".join(sorted(p.name for p in out.iterdir())))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
