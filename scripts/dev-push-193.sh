#!/usr/bin/env bash
# 193 前端快速迭代：本机构建 → 上传 → 替换网关容器里的开发路径 /workspace-dev/。
# 不动正式 /workspace/，不重启容器；容器重建后开发路径消失，重跑本脚本即可。
# 打开：https://<Studio 域名>/vis-backend/workspace-dev/frame.html?project=<项目>&task=<任务>
#   或在 Studio 浏览器控制台执行 localStorage.setItem('foundry.vis.frameUrl','/vis-backend/workspace-dev/frame.html') 后刷新。
# 网关镜像需已包含 /workspace-dev/ 路由（scripts/release-web-193.sh 发布）。
#   SKIP_BUILD=1  复用已有 frontend/dist-site
#   VIS_193_INSTANCE / VIS_WEB_CONTAINER / WORKBENCH  覆盖默认实例、容器与 workbench 命令
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
INSTANCE="${VIS_193_INSTANCE:-i-uf67leztldwwpsck9ugh}"
CONTAINER="${VIS_WEB_CONTAINER:-dojo-vis-web}"
WB="${WORKBENCH:-workbench}"
DEV=/usr/share/nginx/html/workspace-dev

[ "${SKIP_BUILD:-}" = 1 ] || pnpm --dir "$ROOT/frontend" exec vite build
[ -f "$ROOT/frontend/dist-site/frame.html" ] || { echo "frontend/dist-site 缺少 frame.html" >&2; exit 1; }
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
STAMP="$(date +%Y%m%d%H%M%S)"
REVISION="$(git -C "$ROOT" rev-parse --short HEAD)$(git -C "$ROOT" diff --quiet HEAD -- frontend || echo -dirty)"
printf '{"revision":"%s","pushed_at":"%s"}\n' "$REVISION" "$STAMP" >"$ROOT/frontend/dist-site/dev-version.json"
tar -C "$ROOT/frontend/dist-site" -czf "$TMP/site.tgz" .
REMOTE="/tmp/dojo-vis-dev-$STAMP.tgz"
"$WB" upload "$TMP/site.tgz" "$REMOTE" -i "$INSTANCE" -f >/dev/null
"$WB" exec -i "$INSTANCE" --timeout 120 -c "set -e
S=\$(mktemp -d); tar -xzf $REMOTE -C \$S; rm -f $REMOTE
docker exec -u 0 $CONTAINER sh -c 'rm -rf $DEV && mkdir -p $DEV'
docker cp \$S/. $CONTAINER:$DEV/
docker exec -u 0 $CONTAINER chmod -R a+rX $DEV
rm -rf \$S
code=\$(curl -s -o /dev/null -w '%{http_code}' http://10.0.1.193:24569/workspace-dev/frame.html)
echo \"frame.html HTTP \$code\"; [ \"\$code\" = 200 ]"
echo "已推送 $REVISION → $CONTAINER:$DEV"
