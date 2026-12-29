#!/bin/sh
# 回退保留失败数据，恢复至全新目录后切换，不覆盖当前数据库。
set -eu
: "${REPORT_RELEASE_AUTHORIZED:?请确认回退授权}"
: "${REPORT_OLD_IMAGE:?请指定回退镜像摘要}"
: "${REPORT_ENV_FILE:?请指定配套配置}"
: "${REPORT_DATA_DIR:?请指定当前报告数据目录}"
: "${REPORT_NETWORK:?请指定网络}"
: "${REPORT_RELEASE_DIR:?请指定发布包目录}"
: "${REPORT_BACKUP_DIR:?请指定备份目录}"
: "${REPORT_RESTORE_DIR:?请指定尚不存在的新数据目录}"
[ "$REPORT_RELEASE_AUTHORIZED" = yes ] || exit 2
[ ! -e "$REPORT_RESTORE_DIR" ] || { echo '恢复目标已存在，拒绝覆盖' >&2; exit 2; }
case "$REPORT_OLD_IMAGE" in *@sha256:*|sha256:*) ;; *) echo '请使用不可变回退镜像摘要' >&2; exit 2;; esac
export REPORT_ENV_FILE REPORT_DATA_DIR REPORT_NETWORK
parent=$(dirname "$REPORT_RESTORE_DIR")
name=$(basename "$REPORT_RESTORE_DIR")
[ -d "$parent" ] || { echo '请先创建容器UID10001可写的独立恢复父目录' >&2; exit 2; }
[ -f "$REPORT_BACKUP_DIR/report-before-release.zip" ]
# 恢复前核对权限，失败时不停止正在运行的容器，也不修改父目录所有权。
docker run --rm --network none --mount "type=bind,src=$parent,dst=/restore" --entrypoint python "$REPORT_OLD_IMAGE" -c 'import os; assert os.access("/restore",os.W_OK), "恢复父目录必须允许UID10001写入"'
export REPORT_IMAGE="$REPORT_OLD_IMAGE"
docker compose --project-name foundry-report -f "$REPORT_RELEASE_DIR/compose.report.yaml" config --quiet
# 先停止独立Report写入，不停止VIS；恢复失败时保留当前数据和备份。
docker compose --project-name foundry-report -f "$REPORT_RELEASE_DIR/compose.report.yaml" stop dojo-report
docker run --rm --network none --mount "type=bind,src=$REPORT_BACKUP_DIR,dst=/backup,readonly" --mount "type=bind,src=$parent,dst=/restore" --entrypoint ai4e-report "$REPORT_OLD_IMAGE" restore --archive /backup/report-before-release.zip --target "/restore/$name"
export REPORT_IMAGE="$REPORT_OLD_IMAGE" REPORT_DATA_DIR="$REPORT_RESTORE_DIR"
docker compose --project-name foundry-report -f "$REPORT_RELEASE_DIR/compose.report.yaml" up -d --no-deps dojo-report
printf '%s\n' '已切换回退容器；原数据目录仍保留。继续恢复配套Studio/网关版本并从正式入口核验。'
