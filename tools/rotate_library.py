"""Stage a folder of owner-only episodes and optionally switch the active collection."""

import argparse
import hashlib
import json
import re
import shlex
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# This small receiver runs over the established SSH connection. Partial files
# never have a public route. A retry reuses only completely verified objects.
RECEIVER = """
import fcntl,hashlib,os,pathlib,re,shutil,sys,tempfile
data=pathlib.Path(sys.argv[1])
key,size=sys.argv[2],int(sys.argv[3])
if not data.is_dir() or not re.fullmatch('[a-f0-9]{64}',key) or size<1:
    raise SystemExit('Unexpected destination or asset')
os.umask(0o077)
store=data/'rotation'/'objects'
store.mkdir(mode=0o700,parents=True,exist_ok=True)
dest=store/(key+'.mp4')
with (data/'.media-write.lock').open('a') as lock:
    fcntl.flock(lock,fcntl.LOCK_EX)
    if dest.exists():
        if dest.is_symlink() or dest.stat().st_size!=size:
            raise SystemExit('Unexpected object on server')
        print('exists',flush=True)
        sys.exit(0)
    if shutil.disk_usage(data).free < size+5*1024**3:
        raise SystemExit('Upload would leave less than 5 GiB free')
    fd,name=tempfile.mkstemp(dir=store,suffix='.partial')
    try:
        # Reserve blocks on Linux before releasing the shared volume lock.
        os.posix_fallocate(fd,0,size)
        fcntl.flock(lock,fcntl.LOCK_UN)
        print('send',flush=True)
        checksum=hashlib.sha256()
        with os.fdopen(fd,'wb') as target:
            left=size
            while left:
                chunk=sys.stdin.buffer.read(min(1024**2,left))
                if not chunk:raise SystemExit('Incomplete transfer')
                checksum.update(chunk)
                target.write(chunk)
                left-=len(chunk)
            target.flush()
            os.fsync(target.fileno())
        if checksum.hexdigest()!=key:raise SystemExit('Checksum mismatch')
        os.replace(name,dest)
    finally:
        pathlib.Path(name).unlink(missing_ok=True)
"""


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def transfer(ssh: list[str], root: str, path: Path) -> None:
    cmd = shlex.join(["python3", "-c", RECEIVER, root, path.stem, str(path.stat().st_size)])
    with subprocess.Popen([*ssh, cmd], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        flag = proc.stdout.readline()
        if flag == b"send\n":
            with path.open("rb") as source:
                for chunk in iter(lambda: source.read(1024**2), b""):
                    proc.stdin.write(chunk)
        proc.stdin.close()
        if proc.wait() or flag not in (b"send\n", b"exists\n"):
            raise RuntimeError("Staging failed; current episodes have not changed")
        print("Uploaded" if flag == b"send\n" else "Staged", path.name, flush=True)


def load_collection(folder: Path):
    items = []
    for meta in sorted(folder.glob("[0-9]*.json")):
        info = json.loads(meta.read_text(encoding="utf-8"))
        if not re.fullmatch("[a-f0-9]{64}", info["asset"]):
            raise ValueError("Invalid asset ID")
        video = folder / "ready" / (info["asset"] + ".mp4")
        if video.is_symlink() or video.stat().st_size != info["size"] or digest(video) != info["asset"]:
            raise ValueError(f"Corrupt prepared video for episode {info['number']}")
        items.append(
            {
                k: info[k]
                for k in ("number", "title", "source", "creator", "asset", "duration_ms", "size", "cues")
            }
        )
    if not items:
        raise ValueError("No prepared episodes")
    return sorted(items, key=lambda e: e["number"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--host", required=True)
    parser.add_argument("-F", "--ssh-config")
    parser.add_argument("--data-dir", default="/opt/kotobit/data")
    parser.add_argument("--activate", action="store_true", help="publish the verified collection to the owner")
    args = parser.parse_args()
    if args.host.startswith("-"):
        parser.error("Invalid SSH host")
    ssh = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=20"]
    if args.ssh_config:
        ssh.extend(["-F", args.ssh_config])
    ssh.append(args.host)
    folder = args.folder.resolve()
    items = load_collection(folder)
    if args.activate:
        spec = json.loads((folder / "collection.json").read_text(encoding="utf-8"))
        if [v["number"] for v in items] != list(range(1, spec["count"] + 1)):
            raise ValueError("Incomplete season; refusing to switch")

    def stage(v):
        for attempt in range(4):
            try:
                transfer(ssh, args.data_dir, folder / "ready" / (v["asset"] + ".mp4"))
                return
            except (OSError, RuntimeError) as failure:
                if attempt == 3:
                    raise
                print(f"Retrying episode {v['number']} after {failure}", flush=True)
                time.sleep(2**attempt)

    with ThreadPoolExecutor(max_workers=2) as workers:
        list(workers.map(stage, items))
    if not args.activate:
        return
    command = "docker exec -i -w /app/backend kotobit python -m app.private_library"
    current = json.loads(subprocess.check_output([*ssh, command + " current"]))
    retained = {v["asset"] for v in items}
    for previous in current["episodes"]:
        if previous["asset"] in retained:
            continue
        name = previous["asset"]
        if not re.fullmatch("[a-f0-9]{64}", name):
            raise ValueError("Invalid prior asset ID")
        if not any(digest(f) == name for f in folder.parents[1].glob(f"*/*/ready/{name}.mp4")):
            raise ValueError("Keep the previous collection locally before rotating it out")
    payload = {
        "previous": current["revision"],
        "deck_id": spec["deck_id"],
        "title": spec["title"],
        "episodes": items,
    }
    subprocess.run(
        [*ssh, command + " activate"], input=json.dumps(payload, ensure_ascii=False).encode(), check=True
    )


if __name__ == "__main__":
    main()
