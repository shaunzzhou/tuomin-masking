#!/bin/bash

# 文档脱敏工具安装脚本

echo "文档脱敏工具安装脚本"
echo "===================="

# 检查uv是否安装
if ! command -v uv &> /dev/null; then
    echo "正在安装uv..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    if [ $? -ne 0 ]; then
        echo "错误: uv安装失败"
        exit 1
    fi
    echo "uv安装成功"
else
    echo "uv已安装"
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

# 创建虚拟环境
echo "创建虚拟环境..."
uv venv
if [ $? -ne 0 ]; then
    echo "错误: 虚拟环境创建失败"
    exit 1
fi

# 激活虚拟环境
echo "激活虚拟环境..."
source .venv/bin/activate

# 安装依赖
echo "安装项目依赖..."
uv pip install -e .
if [ $? -ne 0 ]; then
    echo "错误: 依赖安装失败"
    exit 1
fi

# 创建必要的目录
echo "创建项目目录..."
mkdir -p data/uploads data/outputs temp templates static/css static/js

# 复制环境变量文件
if [ ! -f ".env" ]; then
    echo "创建环境变量文件..."
    cp env.example .env
    echo "请编辑.env文件配置相关参数"
fi

# 运行测试
echo "运行项目测试..."
uv run python tests/test_project.py
if [ $? -eq 0 ]; then
    echo "✓ 项目测试通过"
else
    echo "⚠ 项目测试失败，但安装完成"
fi

echo ""
echo "安装完成！"
echo "=========="
echo "使用方法:"
echo "1. 启动Web服务: ./start.sh"
echo "2. 命令行使用: uv run python main.py --help"
echo "3. 配置环境变量: 编辑.env文件"
echo ""
echo "访问地址: http://localhost:8000"
