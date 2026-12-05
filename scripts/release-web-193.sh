#!/usr/bin/env bash
# 正式发布 193 VIS 网关（静态站点 + nginx）：本机构建 → 上传 → 193 构建镜像 → 替换容器。
# 旧容器改名保留（停止），新容器同名、同网络别名、同端口；验证失败自动回退。
#   ./scripts/release-web-193.sh            # 发布当前工作区
#   ./scripts/release-web-193.sh rollback <旧容器名>
# 只替换 dojo-vis-web；后端 dojo-vis 不动。前端与网关改动须已提交，镜像标签取提交号。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
INSTANCE="${VIS_193_INSTANCE:-i-uf67leztldwwpsck9ugh}"
CONTAINER="${VIS_WEB_CONTAINER:-dojo-vis-web}"
NETWORK="${VIS_WEB_NETWORK:-dojo-vis-react-production-20261126}"
BIND="${VIS_WEB_BIND:-10.0.1.193:24569}"
RELEASES=/opt/AI4E/dojo-vis/releases
WB="${WORKBENCH:-workbench}"
remote() { "$WB" exec -i "$INSTANCE" --timeout "${2:-300}" -c "$1"; }

if [ "${1:-}" = rollback ]; then
  OLD="${2:?需要旧容器名}"
  remote "set -e; docker rm -f $CONTAINER; docker rename $OLD $CONTAINER; docker start $CONTAINER; docker ps --filter name=^$CONTAINER\$ --format '{{.Names}} {{.Image}} {{.Status}}'"
  exit 0
fi

git -C "$ROOT" diff --quiet HEAD -- frontend deploy || { echo "frontend/ 或 deploy/ 有未提交改动，正式发布须先提交" >&2; exit 1; }
REVISION="$(git -C "$ROOT" rev-parse --short HEAD)"
STAMP="$(date +%Y%m%d%H%M%S)"
TAG="dojo-vis-web:frame-$STAMP-$REVISION"
pnpm --dir "$ROOT/frontend" exec vite build
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
tar -C "$ROOT" -czf "$TMP/context.tgz" deploy/Dockerfile.frontend deploy/nginx.react.conf frontend/dist-site
REMOTE="/tmp/dojo-vis-web-$STAMP.tgz"
"$WB" upload "$TMP/context.tgz" "$REMOTE" -i "$INSTANCE" -f >/dev/null
remote "set -e
DIR=$RELEASES/web-$STAMP; mkdir -p \$DIR/context; tar -xzf $REMOTE -C \$DIR/context; rm -f $REMOTE
docker inspect $CONTAINER >\$DIR/before.private.json
docker build -q -f \$DIR/context/deploy/Dockerfile.frontend -t $TAG \$DIR/context >/dev/null
OLD=$CONTAINER-before-$STAMP
docker stop $CONTAINER >/dev/null; docker rename $CONTAINER \$OLD
if ! docker run -d --name $CONTAINER --restart unless-stopped --network $NETWORK --network-alias $CONTAINER -p $BIND:8080 $TAG >/dev/null; then
  docker rm -f $CONTAINER 2>/dev/null || true; docker rename \$OLD $CONTAINER; docker start $CONTAINER; echo '启动失败，已回退'; exit 1
fi
sleep 2
ok=1
for p in workspace/ workspace/frame.html api/health; do
  c=\$(curl -s -o /dev/null -w '%{http_code}' http://$BIND/\$p); echo \"\$p HTTP \$c\"; [ \"\$c\" = 200 ] || ok=0
done
curl -sI http://$BIND/workspace/frame.html | grep -qi \"frame-ancestors 'self'\" || { echo '缺少 frame-ancestors'; ok=0; }
if [ \$ok != 1 ]; then docker rm -f $CONTAINER; docker rename \$OLD $CONTAINER; docker start $CONTAINER; echo '验证失败，已回退'; exit 1; fi
printf '{\"image\":\"%s\",\"revision\":\"%s\",\"previous_container\":\"%s\"}\n' $TAG $REVISION \$OLD >\$DIR/deployed.json
echo \"已发布 $TAG；旧容器保留为 \$OLD（回退：scripts/release-web-193.sh rollback \$OLD）\"" 600
