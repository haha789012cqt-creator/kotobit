"""Exercise the deployment entry point with local SSH/Docker stand-ins and a real SQLite WAL."""
import json
import os
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest


SCRIPTS = Path(__file__).resolve().parents[1]

FAKE_DOCKER = """#!/usr/bin/env python3
import json, os, signal, sys, sqlite3
from pathlib import Path
args=sys.argv[1:]
state_file=Path(os.environ['STATE'])
s=json.loads(state_file.read_text())
with open(os.environ['EVENTS'],'a') as f: print(json.dumps(args),file=f)
if args[0]=='build':
    root=Path(args[-1])
    files={str(p.relative_to(root)) for p in root.rglob('*') if p.is_file()}
    assert files=={'Dockerfile.prebuilt','backend/requirements.txt','backend/app/code.txt','backend/seed/core.json',
                   'frontend/dist/index.html','packs/kosys_scene_lessons.json'},files
    assert (root/'packs/kosys_scene_lessons.json').read_text()=='{"passages":[]}'
    assert (root/'backend/app/code.txt').read_text()=='committed'
    assert (root/'frontend/dist/index.html').read_text()=='built committed'
    s['tags'][args[args.index('-t')+1]]='new-id'
elif args[:2]==['image','inspect']:
    ident=s['tags'].get(args[-1],args[-1] if args[-1] in ('old-id','new-id') else '')
    if not ident: sys.exit(1)
    print(ident)
elif args[:2]==['image','rm']:
    s['tags'].pop(args[-1],None)
elif args[0]=='inspect':
    c=s['containers'].get(args[-1])
    if not c: sys.exit(1)
    fmt=args[args.index('--format')+1]
    if fmt=='{{.Image}}': print(c)
    elif fmt=='{{.State.Running}}':
        fail = os.getenv('FAIL')
        running = not ((fail=='live' and args[-1]=='kotobit' or fail=='probe' and args[-1]!='kotobit') and c=='new-id')
        print('true' if running else 'false')
    elif 'project.working_dir' in fmt: print('/some-other-project' if os.getenv('FAIL')=='project' else os.environ['REMOTE_DIR'])
    elif 'com.docker.compose.project' in fmt: print('fixture-project')
    elif '/data' in fmt: print(os.environ['REMOTE_DIR']+'/data')
    else: raise AssertionError(fmt)
elif args[0]=='run':
    name=args[args.index('--name')+1]
    assert args[args.index('--network')+1]=='none'
    source=Path(args[args.index('-v')+1].rsplit(':',1)[0])
    assert source!=Path(os.environ['REMOTE_DIR'])/'data'
    if os.getenv('FIRST_DEPLOY')!='1':
        with sqlite3.connect(source/'kotobit.db') as db: assert db.execute('SELECT x FROM original').fetchone()==('from WAL',)
    s['containers'][name]='new-id'
    print(name)
elif args[0]=='exec':
    name=args[1]
    if os.getenv('FAIL')=='live' and name=='kotobit' and s['containers'].get(name)=='new-id': sys.exit(1)
elif args[0]=='tag':
    s['tags'][args[2]]=s['tags'].get(args[1],args[1])
elif args[0]=='compose':
    if 'up' in args:
        s['containers']['kotobit']=s['tags']['kotobit:latest']
        if os.getenv('FAIL')=='interrupt' and s['containers']['kotobit']=='new-id':
            state_file.write_text(json.dumps(s))
            os.kill(os.getppid(),signal.SIGTERM)
    elif 'stop' not in args: raise AssertionError(args)
elif args[0]=='rm':
    s['containers'].pop(args[-1],None)
elif args[0]=='ps':
    if 'kotobit' in s['containers']: print('kotobit')
else: raise AssertionError(args)
state_file.write_text(json.dumps(s))
"""


def command(args, **kwargs):
    return subprocess.run(args, check=True, capture_output=True, text=True, **kwargs).stdout.strip()


@pytest.fixture
def deployment(tmp_path):
    repo = tmp_path / "repo"
    remote = tmp_path / "server's remote dir"
    bins = tmp_path / "bin"
    for p in (repo, remote / "data", bins):
        p.mkdir(parents=True)
    for name, content in {
        "Dockerfile.prebuilt": "FROM scratch", "docker-compose.yml": "services: {}",
        "backend/app/code.txt": "committed", "backend/requirements.txt": "", "backend/seed/core.json": "{}",
        "packs/kosys_scene_lessons.json": '{"passages":[]}', "packs/other.zip": "omit other packs",
        "backend/app/.env": "PRIVATE_FIXTURE_ONLY", "frontend/src/input": "committed", "frontend/package.json": "{}", "frontend/package-lock.json": "{}",
    }.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    shutil.copytree(SCRIPTS, repo / "scripts", ignore=shutil.ignore_patterns("tests"))
    command(["git", "init", "-q"], cwd=repo)
    command(["git", "add", "."], cwd=repo)
    command(["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture"], cwd=repo)
    rev = command(["git", "rev-parse", "HEAD"], cwd=repo)
    (repo / "backend/app/code.txt").write_text("dirty")
    (repo / "frontend/src/input").write_text("dirty")
    (repo / "packs/kosys_scene_lessons.json").write_text("dirty")
    (repo / "backend/data").mkdir()
    (repo / "backend/data/never-ship").write_text("private")
    (repo / ".env").write_text("LOCAL_ONLY=yes")
    (remote / ".env").write_text("SERVER_ONLY=yes")
    (remote / "docker-compose.yml").write_text("original deployed config")
    state, events = tmp_path / "state.json", tmp_path / "events"
    state.write_text(json.dumps({"tags": {"kotobit:latest": "old-id"}, "containers": {"kotobit": "old-id"}}))
    events.touch()
    scripts = {
        "ssh": """#!/bin/sh
if [ "$1" = -F ]; then test "$2" = "$SSH_CONFIG" || exit 81; shift 2; fi
test "$1" = "lab-alias" || exit 82
if [ "${FAIL:-}" = transfer ]; then printf corrupt | bash -c "$2"; else exec bash -c "$2"; fi
""",
        "npm": """#!/bin/sh
set -eu
case "$1" in ci) :;; run) mkdir -p dist; printf 'built %s' "$(cat src/input)" > dist/index.html;; *) exit 92;; esac
""",
        "docker": FAKE_DOCKER,
        "rsync": "#!/bin/sh\nexit 90\n", "scp": "#!/bin/sh\nexit 91\n",
    }
    system_flock = shutil.which("flock")
    if not system_flock:
        scripts["flock"] = "#!/bin/sh\nexit 0\n"  # macOS host; Linux uses util-linux flock.
    for name, body in scripts.items():
        path = bins / name
        path.write_text(body)
        path.chmod(0o755)
    config = tmp_path / "ssh config"
    config.write_text("Host lab-alias\n  HostName fixture.invalid\n")
    env = dict(os.environ, PATH=f"{bins}:{os.environ['PATH']}", REMOTE_HOST="lab-alias", REMOTE_DIR=str(remote),
               SSH_CONFIG=str(config), STATE=str(state), EVENTS=str(events))
    db = sqlite3.connect(remote / "data/kotobit.db")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE original(x TEXT)")
    db.execute("INSERT INTO original VALUES ('from WAL')")
    db.commit()
    yield repo, remote, rev, env, state, events
    db.close()


@pytest.mark.parametrize("failure", ["", "transfer", "probe", "live", "interrupt"])
def test_release_checks_hash_and_preserves_live_data(deployment, failure):
    repo, remote, rev, env, state, events = deployment
    res = subprocess.run([str(repo / "scripts/deploy.sh"), "-F", env["SSH_CONFIG"], rev], cwd=repo.parent,
                         env=dict(env, FAIL=failure), text=True, capture_output=True, timeout=35)
    assert (res.returncode == 0) == (not failure), (res.stdout, res.stderr)
    current = json.loads(state.read_text())
    calls = [json.loads(line) for line in events.read_text().splitlines()]
    assert current["containers"] == {"kotobit": "old-id" if failure else "new-id"}
    assert current["tags"]["kotobit:latest"] == current["containers"]["kotobit"]
    if failure == "transfer":
        assert not calls and "checksum" in res.stderr.lower()
    else:
        assert any(c[0] == "run" for c in calls)
        activations = [c for c in calls if c[0] == "compose" and "up" in c]
        assert len(activations) == {"": 1, "probe": 0, "live": 2, "interrupt": 2}[failure]
        if failure != "probe":
            assert current["tags"]["kotobit:previous"] == "old-id"
        backup, = (remote / "backups").glob("*.db")
        with sqlite3.connect(backup) as saved:
            assert saved.execute("SELECT x FROM original").fetchall() == [("from WAL",)]
    assert (remote / ".env").read_text() == "SERVER_ONLY=yes"
    assert (remote / "docker-compose.yml").read_text() == "original deployed config"
    with sqlite3.connect(remote / "data/kotobit.db") as db:
        assert db.execute("SELECT x FROM original").fetchall() == [("from WAL",)]

def test_first_release_uses_provisioned_env_and_default_ssh_configuration(deployment, tmp_path):
    repo, _, _, env, state, _ = deployment
    fresh = tmp_path / "first release"
    fresh.mkdir()
    (fresh / ".env").write_text("EXISTING_ON_HOST=yes")
    state.write_text(json.dumps({"tags": {}, "containers": {}}))
    env = dict(env, REMOTE_DIR=str(fresh), FIRST_DEPLOY="1")
    del env["SSH_CONFIG"]
    result = subprocess.run([str(repo / "scripts/deploy.sh")], env=env, cwd=tmp_path,
                            text=True, capture_output=True, timeout=35)
    assert result.returncode == 0, result.stderr
    assert json.loads(state.read_text())["containers"] == {"kotobit": "new-id"}
    assert (fresh / "docker-compose.yml").read_text() == "services: {}"
    assert (fresh / ".env").read_text() == "EXISTING_ON_HOST=yes"
    assert not list((fresh / "backups").glob("*.db"))


def test_existing_container_from_another_compose_directory_is_untouched(deployment):
    repo, _, rev, env, state, events = deployment
    res = subprocess.run([str(repo / "scripts/deploy.sh"), rev], env=dict(env, FAIL="project"),
                         text=True, capture_output=True, timeout=35)
    assert res.returncode != 0 and "Compose" in res.stderr
    assert json.loads(state.read_text())["containers"] == {"kotobit": "old-id"}
    assert all(json.loads(line)[0] not in {"build", "run", "tag", "compose"} for line in events.read_text().splitlines())
