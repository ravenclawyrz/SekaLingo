#!/bin/bash
# SekaLingo 打开网页（macOS 双击运行；服务需已启动）
PORT="${1:-8000}"
open "http://127.0.0.1:$PORT"
