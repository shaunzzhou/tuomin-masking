# Tuomin 文档脱敏服务

Tuomin 是一个基于 FastAPI 的中文文档脱敏服务，聚焦识别文档中的敏感信息并生成遮挡后的输出。服务同时暴露 REST API 与简易 Web UI，能够根据文档类型自动选择解析流程并在需要时调用 LLM 辅助识别敏感字段。

## 功能亮点
- `/mask`：上传 PDF、Office、图片等文件并返回脱敏结果文件。
- Web UI：仓库内置简易模板（`templates/index.html`），便于本地调试上传流程。
- 多解析后端：`ProcessingRouter` 根据文件质量在 PyMuPDF、Paddle OCR、Docling 之间自动路由。
- 图像 OCR：`PaddleOCRImageParser` 通过 HTTP API 获取坐标信息，去除了历史上只用于调试的可视化依赖，使部署环境更轻量。
- 规则 + LLM 两阶段识别：`RegexEntityExtractor` 命中高置信实体，`LLMEntityExtractor` 负责长文本补充并带有来源标记。
- 统一输出管理：`OutputManager` 负责生成 PDF/DOCX/PPTX/图片等遮挡结果，并管理原始文件生命周期。
- 指标与日志：默认输出结构化日志；若在 `.env` 中启用 `METRICS_ENABLED=true`，可通过 `/metrics` 暴露 Prometheus 指标。

## 架构速览
```
app.py ──> src/bootstrap.create_app()
              ├─ src/api/                # REST & metrics 路由
              ├─ src/web_app.py          # Web UI 上传入口
              ├─ src/core/               # 设置、认证、日志、指标
              ├─ src/doc_preprocess/     # 文档解析与 OCR 适配
              ├─ src/data_masking/       # Regex + LLM 实体检测与脱敏
              ├─ src/doc_postprocess/    # 输出生成与原生文件回写
              └─ src/services/masking_service.py
```
完整的目录说明可参见 [`REPO_WIKI.md`](REPO_WIKI.md)。

## 快速开始
### 1. 安装依赖
```bash
# （可选）安装 uv 以获得更快的依赖管理
curl -LsSf https://astral.sh/uv/install.sh | sh

# 创建虚拟环境并安装依赖
uv venv
source .venv/bin/activate
uv pip install -r requirements.txt

# 初始化配置
cp env.example .env
# 按需修改 .env 中的 API_KEY、Docling/Paddle OCR、LLM 等变量
```

### 2. 启动服务
```bash
# 推荐脚本：自动安装依赖、注入默认 API key 并启动 uvicorn
./dev.sh

# 或手动执行
export API_KEYS=dev-local-key
python -m uvicorn app:app --host 0.0.0.0 --port 8000 --reload

# 使用 Docker Compose（会读取 .env 并构建镜像）
docker compose up --build
```
访问 `http://localhost:8000` 可打开内置调试页面，或调用 `http://localhost:8000/mask` API。

### 3. 健康检查与体验
```bash
# 健康检查
curl http://localhost:8000/health

# 上传文档并下载遮挡结果（假设使用 dev-local-key）
curl -X POST http://localhost:8000/mask \
     -H "Authorization: Bearer dev-local-key" \
     -F file=@/path/to/sample.pdf \
     -o masked.pdf -OJ
```

## 配置说明
所有运行参数均通过 `.env` 或环境变量注入，对应定义位于 `src/core/settings.py` 与 `src/data_masking/entity_extractors.py`。

- **核心目录设置**：`UPLOAD_DIR`、`OUTPUT_DIR`、`OCR_DEBUG_DIR`、`DEBUG_DIR`。
- **解析策略**：`PREFERRED_PDF_PROCESSOR` 控制首选解析器，`CONFIDENCE_THRESHOLD` 用于质量评估。
- **外部服务**：`DOCLING_API_URL|KEY`、`PADDLE_OCR_API_URL|KEY`。
- **LLM 配置**：`MASKING_LLM_*` 控制 LLM 提示、并发及日志。若未配置模型与 endpoint，LLM 抽取会自动跳过。
- **并发**：`MASKING_CONCURRENT_BLOCKS` 控制文档块并发实体识别数。
- **安全与指标**：`API_KEYS` 管理访问令牌，`METRICS_ENABLED` 控制是否暴露 `/metrics`。

示例配置可参考 [`env.example`](env.example)。

## 仓库结构
```
├── app.py                 # FastAPI 应用入口
├── dev.sh                 # 开发环境启动脚本
├── scripts/               # 额外的安装/启动脚本
├── src/
│   ├── api/               # REST API、认证依赖、指标
│   ├── core/              # 设置、日志、文件管理、认证
│   ├── data_masking/      # 实体提取与脱敏逻辑
│   ├── doc_preprocess/    # 文档解析与 OCR
│   ├── doc_postprocess/   # 输出生成与原生文件回写
│   └── services/         # `MaskingService` 主流程
├── templates/             # Web UI 模板
├── dev_scripts/           # 调试脚本（不会在 CI 中运行）
├── docs/                  # 设计文档与流程说明
└── REPO_WIKI.md           # 维护者使用的结构索引
```

## 开发与测试
- 代码格式：`uv run black src/`、`uv run isort src/`。
- 代码质量：`uv run flake8 src/`。
- 自动化测试：`uv run pytest`（当前仓库未收录 pytest 用例，命令会快速完成）。

## 相关文档
- [`docs/readme.md`](docs/readme.md)：整体流程与模块说明。
- [`docs/masking_strategy.md`](docs/masking_strategy.md)：脱敏策略设计。
- [`docs/llm_configuration.md`](docs/llm_configuration.md)：LLM 抽取配置详解。
- [`docs/cleanup_summary.md`](docs/cleanup_summary.md)：近期清理与重构记录。

如需了解更多文件夹与模块职责，请查阅 [`REPO_WIKI.md`](REPO_WIKI.md)。
