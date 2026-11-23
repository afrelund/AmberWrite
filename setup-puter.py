#!/usr/bin/env python3
"""Install optional Puter dependencies, without signing in or making AI requests."""

import hashlib
import json
import os
import platform
import subprocess
import tarfile
from pathlib import Path
from urllib.request import Request, urlopen

NODE_VERSION = "v26.13.1"
NODE_SHA256 = "5c063e46bab0fbc1c17cc445d7ff129cbdcd0471be6ed83b6ab864f8143bc864"
SDK_VERSION = "2.6.5"
SDK_INTEGRITY = "sha512-4cK8qEKy3k7RpkdEfMO5pwLYVTLx6KNgMJrMIYV/aWHsftnqB+5w9fZLDRnxFdDqmWsqPnIJ8tNh6HFDcAZVNw=="


def main():
    if platform.system() != "Linux" or platform.machine() not in ("x86_64", "amd64"):
        raise SystemExit("This isolated installer currently supports Linux x86-64.")
    data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    root = data / "amberwrite" / "puter"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    root.chmod(0o700)
    name = f"node-{NODE_VERSION}-linux-x64"
    node = root / name / "bin/node"
    if not node.exists():
        archive = root / f"{name}.tar.xz"
        partial = archive.with_suffix(".part")
        print(f"Downloading isolated Node {NODE_VERSION}…", flush=True)
        digest = hashlib.sha256()
        request = Request(
            f"https://nodejs.org/dist/{NODE_VERSION}/{archive.name}",
            headers={"User-Agent": "AMBERWRITE-Puter-setup"},
        )
        with urlopen(request, timeout=90) as response, partial.open("wb") as output:
            while block := response.read(1024 * 1024):
                digest.update(block)
                output.write(block)
        if digest.hexdigest() != NODE_SHA256:
            raise SystemExit("Node checksum mismatch; refusing to install this archive.")
        partial.replace(archive)
        with tarfile.open(archive) as package:
            package.extractall(root, filter="data")
    sdk = root / "sdk"
    sdk.mkdir(exist_ok=True)
    manifest = {"private": True, "dependencies": {"@heyputer/puter.js": SDK_VERSION}}
    package_file = sdk / "package.json"
    expected = json.dumps(manifest, indent=2) + "\n"
    if package_file.exists() and package_file.read_text() != expected:
        raise SystemExit("Puter dependency manifest differs; inspect it before upgrading.")
    package_file.write_text(expected)
    environment = dict(os.environ)
    environment["PATH"] = str(node.parent) + os.pathsep + environment.get("PATH", "")
    environment.pop("NODE_OPTIONS", None)
    environment.pop("NODE_PATH", None)
    npm = node.parent / "npm"
    operation = "ci" if (sdk / "package-lock.json").exists() else "install"
    print(f"Installing pinned Puter SDK {SDK_VERSION}; lifecycle scripts disabled…", flush=True)
    subprocess.run(
        [
            str(node),
            str(npm.resolve()),
            operation,
            "--prefix",
            str(sdk),
            "--ignore-scripts",
            "--no-audit",
            "--no-fund",
        ],
        env=environment,
        check=True,
    )
    lock = json.loads((sdk / "package-lock.json").read_text())
    integrity = lock["packages"]["node_modules/@heyputer/puter.js"].get("integrity")
    if integrity != SDK_INTEGRITY:
        raise SystemExit(
            "Puter SDK integrity differs from the reviewed release; refusing to enable it."
        )
    runtime = {
        "node": str(node),
        "sdk": str(sdk / "node_modules/@heyputer/puter.js/src/init.cjs"),
        "sdk_version": SDK_VERSION,
    }
    (root / "runtime.json").write_text(json.dumps(runtime, indent=2) + "\n")
    print("Puter bridge installed. No sign-in or AI request was made.", flush=True)
    print("In AMBERWRITE: F12 → Backend → Puter → Settings → Sign in.", flush=True)


if __name__ == "__main__":
    main()
