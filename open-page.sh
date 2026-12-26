#!/usr/bin/env bash
# SekaLingo 打开网页（Linux；服务需已启动）
PORT="${1:-8000}"
if command -v xdg-open >/dev/null 2>&1; then
  xdg-open "http://127.0.0.1:$PORT"
elif [ -x .venv/bin/python ]; then
  .venv/bin/python -c "import webbrowser; webbrowser.open('http://127.0.0.1:$PORT')"
else
  python3 -c "import webbrowser; webbrowser.open('http://127.0.0.1:$PORT')"
fi
