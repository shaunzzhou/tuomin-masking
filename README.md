# Tuomin 文档脱敏服务

Tuomin 是一个基于 FastAPI 的中文文档脱敏服务，聚焦识别文档中的敏感信息并生成脱敏后的文件报告。项目同时提供 API 接口与基础 Web 界面，支持多种解析后端（Docling、Paddle OCR、magic-pdf）自动路由处理。

## 功能概览
- `/api/v1/mask` 上传 PDF、Office、图片等文件并获取脱敏结果
- Web UI 体验，上传文件并查看处理状态
- 智能解析路由：根据文件类型与识别置信度在 Docling、Paddle OCR、magic-pdf 之间切换
- 文件生命周期管理（TTL 自动清理）与结构化日志

## 快速开始

### 1. 环境准备
```bash
# 安装 uv（未安装时）
curl -LsSf https://astral.sh/uv/install.sh | sh

# 创建并激活虚拟环境
uv venv
source .venv/bin/activate

# 安装项目依赖
uv pip install -e .

# 初始化配置
cp env.example .env
# 根据需求编辑 .env
```

### 2. 启动服务
```bash
# 推荐：使用脚本启动（含依赖检查与热重载）
./scripts/start.sh

# 或直接运行 uvicorn
python -m uvicorn app:app --host 0.0.0.0 --port 8000 --reload
```

> 如需在 CI/生产中显式调用工厂，可使用 `uv run uvicorn app:create_app --factory --host 0.0.0.0 --port 8000 --reload`。

访问 `http://localhost:8000` 打开 Web UI，或调用 `http://localhost:8000/api/v1/mask` API。

## 项目结构
```
├── app.py                 # FastAPI 应用入口，注册路由与组件
├── dev_scripts/           # 开发调试脚本与样例文件（不纳入 pytest）
│   ├── README.md
│   └── __init__.py
├── data/                  # 运行数据（uploads、outputs、samples 等）
│   └── README.md
├── docs/                  # 技术文档与实施记录
├── scripts/start.sh       # 启动脚本，自动安装依赖并运行 uvicorn
├── src/
│   ├── api/               # REST API 路由
│   ├── core/              # 共用组件（文件管理、日志、认证等）
│   ├── data_masking/      # 脱敏逻辑实现
│   ├── doc_preprocess/    # 文档解析与 OCR 适配器
│   └── web_app.py         # Web UI 路由
└── tests/                 # pytest 自动化测试
```

## 调试脚本
根目录原有的 `test_*.py` 脚本已迁移至 `dev_scripts/`，用于手动调试/回归验证。所需的 PDF、图片样例位于 `data/samples/`。

运行示例：
```bash
uv run python dev_scripts/test_complete_image_masking.py
```

当脚本稳定可自动化时，建议转化为 pytest 并移入 `tests/`。

## Web UI
- 服务内置了一个基础前端（`/`），上传后直接调用共享的 `MaskingService`，与 `/api/v1/mask` 走同一条处理链。
- Web UI 主要用于内网/调试场景，不暴露 API Key；生产部署时如需独立前端，可将其拆分为单独应用并通过 API 交互。

## 开发提示
- API 与 Web 路由通过 `src/dependencies.get_masking_service` 注入共享组件，避免直接引用全局变量。
- `ProcessingRouter` 与 `OutputManager` 在应用启动时创建并复用，减少每次请求的初始化开销。
- `src/services/masking_service.py` 将解析 → 脱敏 → 输出的主流程集中在一个可复用的服务中。
- `src/doc_preprocess/pdf/magic_pdf.py` 提供 magic-pdf 兼容路径，作为 Docling/Paddle OCR 失败时的统一回退。
- PyMuPDF (`fitz`) 仍用于 legacy 转换脚本；如不再需要可评估移除。

## 贡献
欢迎通过 Issue/PR 讨论功能和优化。提交前请确保：
1. `pytest` 通过
2. `uv pip install -e .` 后依赖完整
3. 文档更新与代码一致

---
MIT License


## 测试状态
当前 `tests/` 中保留的部分脚本仍依赖旧模块接口（例如 ModelScope NER、`Data_Masking` 命名空间）。它们暂未更新到新的服务体系，运行 `uv run pytest` 时会跳过/失败这些用例。待迁移完毕前，可参考 `dev_scripts/legacy/` 下的脚本手动验证历史功能。
