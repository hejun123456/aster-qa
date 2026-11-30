#!/usr/bin/env bash
# 滚动升级执行器：先起另一组（新镜像），确认心跳都注册后再停旧组。
#
# 前提：新镜像已经构建好（whalezhao/aster-qa-worker:latest）。
# 并发上限在数据库里全局生效，所以切换期间 8 个 worker 同时在线也不会超额。
#
#   bash scripts/roll-workers.sh
#   STOP_TIMEOUT=120 bash scripts/roll-workers.sh   # 旧组最多等 120 秒收尾
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.roll.yml)
DRAIN_TIMEOUT="${DRAIN_TIMEOUT:-3600}"
REPLICAS="${WORKER_REPLICAS:-4}"

running() {
  docker ps --format '{{.Names}}' | grep -cE "^aster-qa-$1-[0-9]+$" || true
}

ids() {
  docker ps -q --filter "name=^aster-qa-$1-[0-9]+$"
}

heartbeats() {
  docker exec "$(docker compose ps -q postgres)" psql -U qa -d qa_manage -t -A \
    -c "select count(*) from worker_heartbeats where heartbeat_at > now() - interval '30 seconds'"
}

old=""
for svc in worker worker-a worker-b; do
  if [ "$(running "$svc")" -gt 0 ]; then
    if [ -n "$old" ]; then
      echo "同时有多个 worker 组在跑（$old / $svc），先人工处理" >&2
      exit 1
    fi
    old="$svc"
  fi
done

case "$old" in
  worker)   new="worker-a" ;;
  worker-a) new="worker-b" ;;
  worker-b) new="worker-a" ;;
  "")       new="worker-a" ;;  # 首次：把现有 worker 当作旧组时 old 已非空，这里只处理全空的情况
esac
if [ -z "$old" ]; then
  echo "没有正在运行的 worker，按首次部署处理" >&2
fi

before=$(heartbeats)
echo "旧组=${old:-无}  新组=$new  当前心跳=$before"

"${COMPOSE[@]}" up -d --no-deps --scale "$new=$REPLICAS" "$new"

echo "等待新组 $REPLICAS 个心跳注册…"
for _ in $(seq 1 60); do
  if [ "$(heartbeats)" -ge $((before + REPLICAS)) ]; then break; fi
  sleep 2
done
now=$(heartbeats)
if [ "$now" -lt $((before + REPLICAS)) ]; then
  echo "新组心跳没达标（$now < $((before + REPLICAS))），旧组保持不动，请检查：" >&2
  "${COMPOSE[@]}" ps "$new" >&2
  exit 1
fi

if [ -n "$old" ]; then
  # 只发 SIGTERM，不用 docker stop 的计时器：worker 收到后会停止领新任务、
  # 把手上的 run 跑完再退出，不会被超时 SIGKILL（心跳会一直有，也不会被误回收）
  old_ids=$(ids "$old")
  if [ -n "$old_ids" ]; then
    # shellcheck disable=SC2086
    docker kill --signal=TERM $old_ids >/dev/null
  fi
  echo "旧组 $old 已停止接新任务，等待它把手上的 run 跑完（最长 ${DRAIN_TIMEOUT}s）…"
  for _ in $(seq 1 $((DRAIN_TIMEOUT / 5))); do
    if [ "$(running "$old")" -eq 0 ]; then break; fi
    sleep 5
  done
  if [ "$(running "$old")" -gt 0 ]; then
    echo "旧组还有 $(running "$old") 个容器在执行长任务，平台由新组正常提供服务。" >&2
    echo "需要强制停时再手动执行：docker kill -s KILL \$(docker ps -q --filter name=^aster-qa-$old-)" >&2
    exit 2
  fi
  "${COMPOSE[@]}" rm -f "$old" >/dev/null || true
fi

echo "完成：当前执行器组是 $new"