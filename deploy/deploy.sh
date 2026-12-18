#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
test -f .env && test ! -L .env || { echo "Missing .env" >&2; exit 2; }
chmod 600 .env
dc=(docker compose --env-file .env -f compose.yaml)
"${dc[@]}" config --quiet
# Consume the resolved model without saving credentials or sourcing arbitrary shell.
"${dc[@]}" config --format json | python3 -c '
import hashlib,json,os,pathlib,subprocess,sys
m=json.load(sys.stdin)
def docker(*a):
    return subprocess.check_output(["docker",*a],text=True).strip()
docker("compose","version")
if os.environ.get("EXPECTED_DOCKER_ROOT") and docker("info","--format","{{.DockerRootDir}}")!=os.environ["EXPECTED_DOCKER_ROOT"]:
    sys.exit("Wrong Docker data root")
images=set()
dirs=set()
for name,s in m["services"].items():
    images.add(s["image"])
    for v in s.get("volumes",[]):
        if v["type"]!="bind": continue
        src=pathlib.Path(v["source"])
        if src.resolve()!=src: sys.exit(f"Refusing indirect bind: {src}")
        if v["target"] in ("/data","/report-data"):
            dirs.add(src)
        elif not src.exists():
            sys.exit(f"Required bind missing: {src}")
archive=os.environ.get("IMAGE_ARCHIVE")
if archive:
    with open(archive,"rb") as f:
        h=hashlib.sha256()
        for chunk in iter(lambda:f.read(4194304),b""): h.update(chunk)
    if h.hexdigest()!=os.environ.get("IMAGE_SHA256"): sys.exit("Archive SHA256 mismatch")
    docker("image","load","-i",archive)
for image in sorted(images):
    if os.environ.get("PULL_IMAGES")=="1":
        if "@sha256:" not in image: sys.exit("Registry pull requires digest")
        docker("pull",image)
    ident=docker("image","inspect","--format","{{.Id}}",image)
    print(image,ident)
if len(dirs)!=2: sys.exit("Use separate VIS and Report state directories")
for src in dirs:
    if src.is_symlink(): sys.exit(f"Refusing symlink: {src}")
    if not src.exists():
        src.mkdir(mode=0o700,parents=True)
        os.chown(src,10001,10001)
    if not src.is_dir() or src.stat().st_uid!=10001: sys.exit(f"Expected directory owned by 10001: {src}")
for net in m["networks"].values():
    if net.get("external"):
        name=net["name"]
        if name in {"bridge","host","none"}: sys.exit("Use a dedicated network")
        if subprocess.run(["docker","network","inspect",name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode:
            docker("network","create","--driver","bridge",name)
        if docker("network","inspect","--format","{{.Driver}}",name)!="bridge":
            sys.exit("Expected a bridge network")
print("Prepared",m["name"])
'
