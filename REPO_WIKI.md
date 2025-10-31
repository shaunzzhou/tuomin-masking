# Tuomin Repo Wiki

维护者快速了解仓库结构、关键模块与常用命令的索引。文档随代码更新而同步维护。

## 目录总览
| 路径 | 说明 |
| --- | --- |
| `app.py` | FastAPI 入口，调用 `src.bootstrap.create_app()` |
| `src/bootstrap.py` | 应用工厂，注册路由、依赖与生命周期 |
| `src/api/` | REST API、认证、指标路由 |
| `src/web_app.py` | Web UI 上传与下载接口 |
| `src/core/` | 设置、日志、文件管理、认证、指标 |
| `src/doc_preprocess/` | PDF/OCR/Office 解析及质量评估 |
| `src/data_masking/` | Regex + LLM 实体抽取与脱敏实现 |
| `src/doc_postprocess/` | 输出生成器与原生文档写回 |
| `src/services/` | `MaskingService` 主流程、业务编排 |
| `templates/` | Jinja2 模板（Web UI） |
| `dev_scripts/` | 调试脚本（不会纳入 CI） |
| `docs/` | 设计、策略与清理记录 |
| `scripts/` | 安装/启动辅助脚本 |
| `data/` | 运行期生成目录（uploads/outputs/debug/dev_outputs 等） |
| `logs/llm_entities/` | LLM 实体识别日志（按需启用） |

## 服务流水线
1. **上传入口**：`src/api/endpoints.py`、`src/web_app.py` 统一调用 `MaskingService.process_document`。
2. **存储 & 清理**：`src/core/file_manager.FileManager` 负责文件 TTL、定时清理。
3. **解析路由**：`src/doc_preprocess/core/router.ProcessingRouter` 根据扩展名/质量评分选择 PyMuPDF、Paddle OCR、Docling 或 Office 解析器；图像文件统一由 `PaddleOCRImageParser` 处理，不再依赖本地坐标可视化工具。
4. **实体检测**：`src/data_masking/maskers/document_masker.DocumentMasker` 调用 `RegexEntityExtractor` → `LLMEntityExtractor`，并标记 `detected_by`。
5. **脱敏落地**：`src/data_masking/maskers/data_masker.DataMasker` 逆序替换文本，`MaskingChangeTracker` 记录统计信息。
6. **结果产出**：`src/doc_postprocess/core/output_manager.OutputManager` 选择 PDF/DOCX/PPTX/图像生成器或原生写回。
7. **响应与指标**：返回 `MaskedResponse` 元数据，`src/core/metrics` 更新 Prometheus 指标，`src/core/logging` 输出结构化日志。

## 配置要点
- `.env` 示例：参考 [`env.example`](env.example)。
- 关键变量：`API_KEYS`、`UPLOAD_DIR`、`OUTPUT_DIR`、`PREFERRED_PDF_PROCESSOR`、`DOCLING_API_URL|KEY`、`PADDLE_OCR_API_URL|KEY`。
- LLM 相关：`MASKING_LLM_ENDPOINT`、`MASKING_LLM_MODEL`、`MASKING_LLM_MAX_WORKERS`、`MASKING_LLM_MAX_LENGTH`、`MASKING_LLM_ENTITY_LOG(_DIR)`。
- 关闭指标：`METRICS_ENABLED=false`。

## 常用命令
```bash
./scripts/install.sh    # 初始化 .venv、安装依赖并创建数据目录
./dev.sh                # 快速启动开发服务器 (uvicorn --reload)
docker compose up --build  # 以容器方式运行服务
uv run pytest           # 运行 pytest（若存在用例）
uv run black src/       # 代码格式化
uv run isort src/       # 导入排序
uv run flake8 src/      # 静态检查
```

## 数据与输出
- 上传文件写入 `data/uploads/`，脱敏结果存于 `data/outputs/`。
- 调试脚本生成的 artefacts 位于 `data/dev_outputs/`、`data/debug/`。
- 启用 `MASKING_LLM_ENTITY_LOG=1` 时，LLM 命中详情写入 `logs/llm_entities/`。

## 开发调试脚本
- `dev_scripts/debug_pdf_masking.py`：逐页检查 PDF 解析与遮挡结果，快速定位异常页面。
- `dev_scripts/inspect_step_outputs.py`：串行打印 `MaskingService` 各阶段输出（ParsedDocument → content_list → entities → mask_result）。
- `dev_scripts/export_content_list.py`：解析单个源文件并将 `content_list` 写入 CSV（可选 JSON），用于独立复现实体识别输入。
- `dev_scripts/run_masking_from_csv.py`：读取 `content_list` CSV，直接运行 Regex+LLM 脱敏流程，输出带有遮挡详情的 JSON。

## 文档索引
- `README.md`：用户级快速开始与功能概览。
- `docs/readme.md`：流程与模块详细说明。
- `docs/masking_strategy.md`：脱敏策略与调优建议。
- `docs/llm_configuration.md`：LLM 集成配置说明。
- `docs/cleanup_summary.md`：近期清理与重构记录。
- `docs/other_label_removal.md`：关于移除 `other` 标签的背景。

保持此文档与代码结构同步，可帮助新成员快速上手并避免遗漏关键目录。
