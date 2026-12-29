#!/bin/sh
# 仅在正式发布另行获授权后，由操作者在目标机器显式执行；本次不运行。
set -eu
: "${REPORT_RELEASE_AUTHORIZED:?请在确认发布范围后设置此变量}"
: "${REPORT_IMAGE:?请设置审核后的候选镜像摘要}"
: "${REPORT_ENV_FILE:?请设置报告配置的绝对路径}"
: "${REPORT_DATA_DIR:?请设置独立报告数据盘}"
: "${REPORT_NETWORK:?请设置既有VIS网络}"
: "${REPORT_RELEASE_DIR:?请设置发布包绝对目录}"
: "${REPORT_BACKUP_DIR:?请设置独立备份目录}"
: "${REPORT_OLD_IMAGE:?请记录现有镜像摘要；首次部署写none}"
[ "$REPORT_RELEASE_AUTHORIZED" = yes ] || exit 2
[ -d "$REPORT_DATA_DIR" ] && [ -d "$REPORT_BACKUP_DIR" ]
[ "$REPORT_DATA_DIR" != "$REPORT_BACKUP_DIR" ]
case "$REPORT_IMAGE" in *@sha256:*|sha256:*) ;; *) echo '请使用不可变镜像摘要' >&2; exit 2;; esac
export REPORT_IMAGE REPORT_ENV_FILE REPORT_DATA_DIR REPORT_NETWORK
compose() { docker compose --project-name foundry-report -f "$REPORT_RELEASE_DIR/compose.report.yaml" "$@"; }
compose config --quiet
# UID10001须能写入数据/备份目录；不替操作者修改现有数据盘权限。
docker run --rm --network none --mount "type=bind,src=$REPORT_DATA_DIR,dst=/data" --mount "type=bind,src=$REPORT_BACKUP_DIR,dst=/backup" --entrypoint python "$REPORT_IMAGE" -c 'import os; assert os.access("/data",os.W_OK) and os.access("/backup",os.W_OK), "请为容器UID10001准备可写的独立数据和备份目录"'
# SQLite在线备份需要允许WAL协调文件；CLI只写备份和SQLite自身协调文件。
if [ "$REPORT_OLD_IMAGE" != none ]; then
  docker run --rm --network none --mount "type=bind,src=$REPORT_DATA_DIR,dst=/data" --mount "type=bind,src=$REPORT_BACKUP_DIR,dst=/backup" --entrypoint ai4e-report "$REPORT_OLD_IMAGE" --data-root /data backup --output /backup/report-before-release.zip
fi
compose up -d --no-deps dojo-report
compose exec -T dojo-report python -c 'import urllib.request; print(urllib.request.urlopen("http://127.0.0.1:8092/report/api/health",timeout=10).read().decode())'
# 本脚本不修改网关或Studio；其配置、测试与重启属于单独审核的宿主发布范围。
printf '%s\n' 'Report容器已启动。继续核对实际镜像、安装包、viewer摘要和正式入口资源，再执行正式网页冒烟。'
