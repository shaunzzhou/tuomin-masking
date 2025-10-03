#!/bin/bash

# 文档脱敏工具启动脚本

echo "文档脱敏工具启动脚本"
echo "===================="

# 检查uv是否安装
if ! command -v uv &> /dev/null; then
    echo "错误: uv未安装，请先安装uv"
    echo "安装命令: curl -LsSf https://astral.sh/uv/install.sh | sh"
    exit 1
fi

# 检查Python版本
python_version=$(python --version 2>&1 | grep -o '[0-9]\+\.[0-9]\+' | head -n 1)
if [ -z "$python_version" ]; then
    echo "错误: 无法检测Python版本"
    exit 1
fi

# 简单的版本比较（不需要bc命令）
major_version=$(echo $python_version | cut -d. -f1)
minor_version=$(echo $python_version | cut -d. -f2)

if [ "$major_version" -lt 3 ] || ([ "$major_version" -eq 3 ] && [ "$minor_version" -lt 9 ]); then
    echo "错误: Python版本过低，需要3.9或更高版本"
    echo "当前版本: $python_version"
    exit 1
fi

echo "Python版本: $python_version"

# 创建虚拟环境（如果不存在）
if [ ! -d ".venv" ]; then
    echo "创建虚拟环境..."
    uv venv
fi

# 激活虚拟环境
echo "激活虚拟环境..."
source .venv/bin/activate

# 安装依赖
echo "安装依赖..."
uv pip install -e .

# 创建必要的目录
mkdir -p data/uploads data/outputs data/temp data/cache data/debug data/dev_outputs data/samples

# 复制环境变量文件
if [ ! -f ".env" ]; then
    echo "创建环境变量文件..."
    cp env.example .env
    echo "请编辑.env文件配置相关参数"
fi

# 启动Web服务器（开发模式，启用自动重载）
echo "启动Web服务器（开发模式）..."
echo "访问地址: http://localhost:8000"
echo "按Ctrl+C停止服务器"
echo "代码修改后会自动重载"

cd "$(dirname "$0")/.."
python -m uvicorn app:app --host 0.0.0.0 --port 8000 --reload
