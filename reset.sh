#!/usr/bin/env bash
# SekaLingo 恢复出厂设置（macOS / Linux）：清空剧情数据与用户数据
set -u
cd "$(dirname "$0")"

UD="$HOME/.pjsk_searcher"
if [ -f "$UD/server.pid" ]; then
  pid=$(cat "$UD/server.pid" 2>/dev/null || true)
  if [ -n "${pid:-}" ] && kill -0 "$pid" 2>/dev/null; then
    echo "停止运行中的服务 (PID $pid)..."
    kill "$pid" 2>/dev/null || true
    sleep 2
    kill -9 "$pid" 2>/dev/null || true
  fi
fi

if [ -n "${PJSK_DATA_DIR:-}" ]; then
  DD="$PJSK_DATA_DIR"
elif [ "$(uname)" = "Darwin" ]; then
  DD="$HOME/Library/Application Support/pjsk-search"
else
  DD="$HOME/.local/share/pjsk-search"
fi

echo "将清空："
echo "  剧情数据与索引: $DD"
echo "  用户数据:        $UD"
read -r -p "确认继续？(y/N) " ans
case "$ans" in
  y|Y|yes) ;;
  *) echo "已取消。"; exit 0 ;;
esac
rm -rf "$DD" "$UD"
echo "全部数据已清空，下次启动即为全新安装状态。"
