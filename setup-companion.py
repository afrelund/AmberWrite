#!/usr/bin/env python3
"""Build the pinned CPU inference runtime and download verified model weights.

Only setup needs internet. Normal companion use starts a local executable and
does not use a service, HTTP listener, subscription or API key.
"""

import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import venv
from pathlib import Path
from urllib.request import Request, urlopen

LLAMA_REVISION = "f4f6f2e7db76e98c95cc9b7fc608ea669c806044"
MODEL_REPO = "google/gemma-4-E2B-it-qat-q4_0-gguf"
MODEL_REVISION = "675cff42a74c774d6cb76f76d8eacb49b48c9b93"
MODEL_FILE = "gemma-4-E2B_q4_0-it.gguf"
MODEL_SHA256 = "fa401b55b07ee70a54c6dae3903c783a6e65064312529ea57175cb5f8dec6634"


def download(url: str, target: Path, digest: str | None = None) -> None:
    if target.exists() and (digest is None or sha256(target) == digest):
        print(f"Already available: {target.name}", flush=True)
        return
    partial = target.with_name(target.name + ".part")
    request = Request(url, headers={"User-Agent": "AMBERWRITE-local-setup/0.1"})
    with urlopen(request, timeout=90) as response, partial.open("wb") as output:
        total = int(response.headers.get("Content-Length", 0))
        count = 0
        next_report = 0
        while chunk := response.read(2 * 1024 * 1024):
            output.write(chunk)
            count += len(chunk)
            if count >= next_report:
                print(
                    f"{target.name}: {count // (1024 * 1024)} MiB"
                    + (f" / {total // (1024 * 1024)} MiB" if total else ""),
                    flush=True,
                )
                next_report = count + 64 * 1024 * 1024
    if digest is not None and sha256(partial) != digest:
        raise RuntimeError(f"Checksum mismatch: {partial}. Not installing these weights.")
    partial.replace(target)


def sha256(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(8 * 1024 * 1024):
            result.update(block)
    return result.hexdigest()


def main() -> None:
    data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    root = data / "amberwrite" / "ai"
    root.mkdir(parents=True, exist_ok=True)
    print(f"Installing under {root}", flush=True)
    model = root / MODEL_FILE
    # Download first, so an interrupted build never needs another model download.
    download(
        f"https://huggingface.co/{MODEL_REPO}/resolve/{MODEL_REVISION}/{MODEL_FILE}?download=true",
        model,
        MODEL_SHA256,
    )
    licenses = root / "licenses"
    licenses.mkdir(exist_ok=True)
    download(
        "https://www.apache.org/licenses/LICENSE-2.0.txt",
        licenses / "Gemma-Apache-2.0.txt",
    )
    download(
        f"https://huggingface.co/{MODEL_REPO}/raw/{MODEL_REVISION}/README.md",
        licenses / "Gemma-model-card.txt",
    )
    tools = root / "build-env"
    if not (tools / "bin" / "python").exists():
        venv.create(tools, with_pip=True)
    subprocess.run(
        [str(tools / "bin/python"), "-m", "pip", "install", "cmake>=3.20,<5", "ninja>=1.11,<2"],
        check=True,
    )
    source = root / f"llama.cpp-{LLAMA_REVISION}"
    archive = root / f"llama.cpp-{LLAMA_REVISION}.tar.gz"
    if not source.exists():
        download(f"https://codeload.github.com/ggml-org/llama.cpp/tar.gz/{LLAMA_REVISION}", archive)
        with tarfile.open(archive) as compressed:
            compressed.extractall(root, filter="data")
    shutil.copyfile(source / "LICENSE", licenses / "llama.cpp-MIT.txt")
    build = source / "build"
    subprocess.run(
        [
            str(tools / "bin/cmake"),
            "-S",
            str(source),
            "-B",
            str(build),
            "-G",
            "Ninja",
            f"-DCMAKE_MAKE_PROGRAM={tools / 'bin/ninja'}",
            "-DCMAKE_BUILD_TYPE=Release",
            "-DGGML_NATIVE=ON",
            "-DGGML_CUDA=OFF",
            "-DGGML_VULKAN=OFF",
            "-DLLAMA_CURL=OFF",
            "-DLLAMA_OPENSSL=OFF",
            "-DLLAMA_BUILD_TESTS=OFF",
            "-DLLAMA_BUILD_EXAMPLES=OFF",
            "-DLLAMA_BUILD_SERVER=OFF",
            "-DLLAMA_BUILD_TOOLS=ON",
        ],
        check=True,
    )
    subprocess.run(
        [
            str(tools / "bin/cmake"),
            "--build",
            str(build),
            "--target",
            "llama-completion",
            "-j",
            "2",
        ],
        check=True,
    )
    configuration = {
        "executable": str(build / "bin" / "llama-completion"),
        "model": str(model),
        "model_sha256": MODEL_SHA256,
        "model_name": "Google Gemma 4 E2B",
        "model_repo": MODEL_REPO,
        "runtime_revision": LLAMA_REVISION,
        "model_revision": MODEL_REVISION,
        "threads": 2,
        "context_size": 4096,
        "max_tokens": 256,
    }
    (root / "runtime.json").write_text(json.dumps(configuration, indent=2) + "\n")
    print("Local companion installed. Open AMBERWRITE and press F12.", flush=True)


if __name__ == "__main__":
    main()
