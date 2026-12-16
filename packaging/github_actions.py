"""Select hosted runners and transfer exactly the verified files for each platform."""
import argparse
import hashlib
import json
import shutil

from build import OUT, ROOT, current_target, products

RUNNERS = {
    "linux-amd64": "ubuntu-24.04",
    "linux-arm64": "ubuntu-24.04-arm",
    "windows-amd64": "windows-2025",
    "windows-arm64": "windows-11-arm",
    "macos-amd64": "macos-15-intel",
    "macos-arm64": "macos-15",
}


def matrix(target):
    targets = RUNNERS if target == "all" else [target]
    return {"include": [
        {"target": name, "runner": RUNNERS[name], "arch": "x64" if name.endswith("amd64") else "arm64"}
        for name in targets
    ]}


def verified_files(target, folder):
    files = {}
    for name in products(target):
        path = folder / name
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Invalid product: {name}")
        with path.open("rb") as stream:
            files[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    checksums = folder / "SHA256SUMS"
    rows = [f"{digest}  {name}" for name, digest in files.items()]
    if checksums.is_symlink() or checksums.read_text(encoding="ascii").splitlines() != rows:
        raise ValueError(f"Unexpected files or checksum mismatch for {target}")
    return files


def stage(target, source, destination):
    if target != current_target():
        raise ValueError("Artifact target does not match the native build")
    files = verified_files(target, source)
    destination.mkdir(parents=True)
    for name in [*files, "SHA256SUMS"]:
        shutil.copyfile(source / name, destination / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("matrix").add_argument("target", choices=["all", *RUNNERS])
    commands.add_parser("stage").add_argument("target", choices=RUNNERS)
    args = parser.parse_args()
    if args.command == "matrix":
        print("matrix=" + json.dumps(matrix(args.target), separators=(",", ":")))
    else:
        stage(args.target, OUT, ROOT / "build/artifact")


if __name__ == "__main__":
    main()
