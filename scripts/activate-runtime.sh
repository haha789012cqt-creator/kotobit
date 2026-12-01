#!/usr/bin/env bash
# Executed on the Docker host by deploy.sh; stdin contains the runtime archive.
set -euo pipefail
umask 077
remote_dir=$1
revision=$2
digest=$3
cd "$remote_dir"
remote_dir=$PWD
[[ -f .env ]] || { echo "Missing server configuration at $remote_dir/.env" >&2; exit 1; }
exec 9>.deployment.lock
flock -n 9 || { echo 'Another deployment is active.' >&2; exit 1; }

stage=$(mktemp -d "$remote_dir/.deploy.XXXXXXXX")
image="kotobit:$revision"
probe="kotobit-check-${stage##*.}"
compose=(docker compose)
previous_image=
previous_latest=
previous_running=false
switch_pending=false
probe_id=

healthy() {
    local container=$1 attempt
    for ((attempt=0; attempt<40; attempt++)); do
        [[ $(docker inspect --format '{{.State.Running}}' "$container" 2>/dev/null) == true ]] || return 1
        if docker exec "$container" python -c '
import json, sys, urllib.request
with urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=2) as response:
    sys.exit(json.load(response).get("status") != "ok")
' >/dev/null 2>&1; then return 0; fi
        sleep 1
    done
    return 1
}

activate() {
    local id=$1
    docker tag "$id" kotobit:latest &&
        "${compose[@]}" up -d --no-build --pull never kotobit &&
        [[ $(docker inspect --format '{{.Image}}' kotobit) == "$id" ]] &&
        healthy kotobit
}

cleanup() {
    local result=$?
    trap - EXIT HUP INT TERM
    set +e
    if [[ -n $probe_id ]]; then docker rm -f "$probe_id" >/dev/null 2>&1; fi
    if $switch_pending; then
        if [[ -n $previous_image ]]; then
            echo "Activation failed; restoring $previous_image" >&2
            if activate "$previous_image"; then
                if [[ $previous_running != true ]]; then "${compose[@]}" stop kotobit; fi
                echo 'Previous image restored.' >&2
            else
                echo 'Rollback failed; inspect the kotobit container and the pre-deploy backup.' >&2
            fi
        else
            if [[ $(docker inspect --format '{{.Image}}' kotobit 2>/dev/null) == "$candidate_id" ]]; then
                docker rm -f kotobit >/dev/null
            fi
            if [[ -n $previous_latest ]]; then docker tag "$previous_latest" kotobit:latest
            else docker image rm kotobit:latest >/dev/null 2>&1; fi
        fi
    fi
    rm -rf -- "$stage"
    exit "$result"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

cat > "$stage/runtime.tgz"
if ! (cd "$stage" && printf '%s  runtime.tgz\n' "$digest" | sha256sum -c - >/dev/null); then
    echo 'Runtime archive checksum mismatch.' >&2
    exit 1
fi
tar -xzf "$stage/runtime.tgz" -C "$stage"
rm "$stage/runtime.tgz"

data_dir="$remote_dir/data"
existing=$(docker ps -a --filter 'name=^/kotobit$' --format '{{.Names}}')
if [[ $existing == kotobit ]]; then
    previous_dir=$(docker inspect --format '{{with index .Config.Labels "com.docker.compose.project.working_dir"}}{{.}}{{end}}' kotobit)
    if [[ -n $previous_dir && ! $previous_dir -ef $remote_dir ]]; then
        echo 'The existing container belongs to a different Compose directory.' >&2
        exit 1
    fi
    project=$(docker inspect --format '{{with index .Config.Labels "com.docker.compose.project"}}{{.}}{{end}}' kotobit)
    if [[ -n $project ]]; then compose+=(-p "$project"); fi
    previous_image=$(docker inspect --format '{{.Image}}' kotobit)
    previous_running=$(docker inspect --format '{{.State.Running}}' kotobit)
    data_dir=$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Source}}{{end}}{{end}}' kotobit)
    [[ -n $data_dir && -f $data_dir/kotobit.db ]] || { echo 'Cannot locate the existing application database.' >&2; exit 1; }
fi
previous_latest=$(docker image inspect --format '{{.Id}}' kotobit:latest 2>/dev/null || true)
docker build -f "$stage/context/Dockerfile.prebuilt" --label "org.opencontainers.image.revision=$revision" -t "$image" "$stage/context"
candidate_id=$(docker image inspect --format '{{.Id}}' "$image")
mkdir -p "$stage/probe-data" "$remote_dir/backups"
if [[ -f $data_dir/kotobit.db ]]; then
    python3 - "$data_dir/kotobit.db" "$remote_dir/backups" "$stage/probe-data" "$revision" <<'PY'
import os, pathlib, shutil, sqlite3, sys, tempfile
from contextlib import closing
from datetime import datetime, timezone
database, backups, probe = map(pathlib.Path, sys.argv[1:4])
with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)) as source:
    size = source.execute('PRAGMA page_count').fetchone()[0] * source.execute('PRAGMA page_size').fetchone()[0]
    copies = 2 if backups.stat().st_dev == probe.stat().st_dev else 1
    if min(shutil.disk_usage(backups).free, shutil.disk_usage(probe).free) < size * copies + 128 * 1024**2:
        sys.exit('Insufficient space for SQLite backup, isolated probe and 128 MiB free space.')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    fd, tmp = tempfile.mkstemp(prefix=f'pre-{stamp}-{sys.argv[4][:12]}-', suffix='.partial', dir=backups)
    os.close(fd)
    partial = pathlib.Path(tmp)
    try:
        with closing(sqlite3.connect(partial)) as dest:
            source.backup(dest, pages=512)
            if dest.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                sys.exit('SQLite backup did not pass quick_check.')
        backup = partial.with_suffix('.db')
        partial.replace(backup)
        print(f'Online SQLite backup: {backup}', flush=True)
        shutil.copyfile(backup, probe / 'kotobit.db')
    finally:
        partial.unlink(missing_ok=True)
PY
fi

probe_id=$(docker run -d --rm --name "$probe" --network none --memory=512m --user "$(id -u):$(id -g)" \
    --env-file "$remote_dir/.env" -e APP_ENV=production -e DATA_DIR=/data -e PORT=8000 \
    -v "$stage/probe-data:/data" "$candidate_id")
healthy "$probe_id" || { echo 'Candidate failed its isolated health check.' >&2; exit 1; }
docker rm -f "$probe_id" >/dev/null
probe_id=

# Preserve the deployed Compose project and any operator-maintained overrides.
if [[ ! -e compose.yaml && ! -e compose.yml && ! -e docker-compose.yaml && ! -e docker-compose.yml ]]; then
    cp "$stage/docker-compose.yml" docker-compose.yml
fi
if [[ -n $previous_image && $previous_image != "$candidate_id" ]]; then docker tag "$previous_image" kotobit:previous; fi
switch_pending=true
activate "$candidate_id" || { echo 'Candidate failed live health or image identity verification.' >&2; exit 1; }
switch_pending=false
echo "Deployed $revision ($candidate_id)."
