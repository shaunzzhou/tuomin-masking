#!/bin/bash
set -euo pipefail

printf '\n== Tuomin 环境初始化 ==\n'

if ! command -v uv >/dev/null 2>&1; then
  echo "未检测到 uv，将自动安装..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

echo "创建虚拟环境 (.venv)"
uv venv --python "$(command -v python3)"

source .venv/bin/activate

echo "安装依赖 (requirements.txt)"
uv pip install -r requirements.txt

mkdir -p data/uploads data/outputs data/ocr data/debug logs/llm_entities

echo "确保 env 配置"
if [ ! -f .env ]; then
  cp env.example .env
  echo "已生成 .env，请根据实际环境修改。"
fi

echo "安装完成。可执行 ./dev.sh 或 docker compose up --build 启动服务。"
