#!/usr/bin/env bash
set -euo pipefail

usage() { echo 'Usage: scripts/deploy.sh [-F ssh_config] [git_revision]'; }
ssh_config=${SSH_CONFIG:-}
while getopts ':F:h' opt; do
    case "$opt" in F) ssh_config=$OPTARG;; h) usage; exit 0;; *) usage >&2; exit 2;; esac
done
shift "$((OPTIND - 1))"
if (( $# > 1 )); then usage >&2; exit 2; fi

repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
revision=$(git -C "$repo" rev-parse --verify --end-of-options "${1:-HEAD}^{commit}")
remote_host=${REMOTE_HOST:-root@8.133.164.205}
remote_dir=${REMOTE_DIR:-/opt/kotobit}
[[ $remote_host != -* && $remote_dir == /* ]] || { echo 'Expected an SSH host and absolute REMOTE_DIR.' >&2; exit 2; }
ssh_cmd=(ssh)
if [[ -n $ssh_config ]]; then ssh_cmd+=(-F "$ssh_config"); fi

stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
mkdir -p "$stage/src" "$stage/bundle/context/frontend"
git -C "$repo" archive "$revision" backend/app backend/seed backend/requirements.txt packs/kosys_scene_lessons.json frontend \
    Dockerfile.prebuilt docker-compose.yml ':(glob,exclude)**/.env' ':(glob,exclude)**/.env.*' | tar -x -C "$stage/src"
echo "Building frontend for $revision"
(cd "$stage/src/frontend" && npm ci --no-audit --no-fund && npm run build)

mv "$stage/src/backend" "$stage/src/packs" "$stage/src/Dockerfile.prebuilt" "$stage/bundle/context/"
mv "$stage/src/frontend/dist" "$stage/bundle/context/frontend/"
mv "$stage/src/docker-compose.yml" "$stage/bundle/"
COPYFILE_DISABLE=1 tar --exclude='.env' --exclude='.env.*' -czf "$stage/runtime.tgz" -C "$stage/bundle" context docker-compose.yml

# SSH executes its command through the login shell. Quote every argument, including paths containing spaces.
remote_command=$(python3 - "$repo/scripts/activate-runtime.sh" "$stage/runtime.tgz" "$remote_dir" "$revision" <<'PY'
import hashlib, pathlib, shlex, sys
script, archive, directory, revision = sys.argv[1:]
digest = hashlib.sha256()
with open(archive, 'rb') as bundle:
    for chunk in iter(lambda: bundle.read(1024 * 1024), b''):
        digest.update(chunk)
print(shlex.join(['bash', '-c', pathlib.Path(script).read_text(), 'kotobit-deploy', directory, revision, digest.hexdigest()]))
PY
)
echo "Shipping $revision to $remote_host"
"${ssh_cmd[@]}" "$remote_host" "$remote_command" < "$stage/runtime.tgz"
