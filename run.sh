#!/bin/bash

# 行驶证年检页 OCR 服务启动脚本

# 检查是否设置了 API Key
if [ -z "$DASHSCOPE_API_KEY" ]; then
    echo "错误: 请先设置 DASHSCOPE_API_KEY 环境变量"
    echo "例如: export DASHSCOPE_API_KEY=your_api_key_here"
    exit 1
fi

# 检查是否安装了依赖
if ! python -c "import fastapi" 2>/dev/null; then
    echo "正在安装依赖..."
    pip install -r requirements.txt
fi

# 启动服务
echo "正在启动服务..."
echo "访问地址: http://localhost:8000"
uvicorn app:app --reload --host 0.0.0.0 --port 8000

