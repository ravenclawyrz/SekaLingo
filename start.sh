#!/usr/bin/env bash
# SekaLingo 启动脚本：双击 启动.bat（Windows/WSL）或直接运行本脚本（Linux/WSL）
# 职责：自动准备后端环境（虚拟环境/用户级安装兜底）→ 检查前端 → 启动服务
set -u
cd "$(dirname "$0")"

# 1) 后端环境：健康检查 → 自动创建/修复 → 用户级安装兜底
if [ -x .venv/bin/python ] && .venv/bin/python -c 'import uvicorn' 2>/dev/null; then
  .venv/bin/python -c 'import fugashi' 2>/dev/null \
    || .venv/bin/pip install -q -r backend/requirements_analysis.txt 2>/dev/null \
    || echo "提示：形态分析依赖（fugashi）不可用，读音归一化与形态通配符将降级"
  echo "后端环境就绪。"
else
  echo "首次运行（或环境损坏）：自动安装后端依赖，约 1-2 分钟，请勿关闭窗口..."
  if ! command -v python3 >/dev/null 2>&1; then
    echo "错误：没有找到 python3。请先安装 Python 3.10+："
    echo "  Windows/WSL：sudo apt update && sudo apt install -y python3 python3-pip python3-venv"
    echo "  macOS：安装 https://www.python.org/downloads/（或 brew install python）"
    exit 1
  fi
  if python3 -m venv --clear .venv 2>/dev/null \
     && .venv/bin/pip install -q -r backend/requirements.txt 2>/dev/null; then
    .venv/bin/pip install -q -r backend/requirements_analysis.txt 2>/dev/null \
      || echo "提示：形态分析依赖（fugashi）安装失败，读音归一化与形态通配符将不可用"
    echo "虚拟环境创建完成。"
  else
    echo "虚拟环境不可用（可能缺少 python3-venv），改用用户级安装..."
    if python3 -m pip install --user -q -r backend/requirements.txt 2>/dev/null \
       && python3 -c 'import uvicorn' 2>/dev/null; then
      python3 -m pip install --user -q -r backend/requirements_analysis.txt 2>/dev/null \
        || echo "提示：形态分析依赖（fugashi）安装失败，读音归一化与形态通配符将不可用"
      echo "用户级安装完成。"
    else
      echo "用户级安装被系统策略阻止，尝试放宽安装..."
      if python3 -m pip install --break-system-packages --user -q \
         -r backend/requirements.txt 2>/dev/null \
         && python3 -c 'import uvicorn' 2>/dev/null; then
        python3 -m pip install --break-system-packages --user -q \
          -r backend/requirements_analysis.txt 2>/dev/null \
          || echo "提示：形态分析依赖（fugashi）安装失败，读音归一化与形态通配符将不可用"
        echo "安装完成。"
      else
        echo "错误：依赖安装失败。请检查网络后在终端重试："
        echo "  cd '$(pwd)'"
        echo "  python3 -m pip install --user -r backend/requirements.txt"
        echo "（缺少 venv 时：Linux sudo apt install -y python3-venv；macOS 重装 python.org 版本）"
        exit 1
      fi
    fi
  fi
fi

# 2) 前端构建产物
if [ -f webapp/dist/index.html ]; then
  echo "前端就绪。"
else
  echo "警告：缺少 webapp/dist。请重新下载完整包，或执行："
  echo "  cd webapp && npm install && npm run build"
fi

# 3) 启动后端（剧情数据缺失时应用内会引导一键更新）
if [ -x .venv/bin/python ] && .venv/bin/python -c 'import uvicorn' 2>/dev/null; then
  exec .venv/bin/python backend/main.py "$@"
else
  exec python3 backend/main.py "$@"
fi
