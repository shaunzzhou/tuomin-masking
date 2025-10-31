# Developer Debug Scripts

该目录存放日常排障用的辅助脚本，不会被 pytest 或 CI 采集。所有脚本均假设你已经在项目根目录下激活虚拟环境。

## 可用脚本
- `debug_pdf_masking.py`：给定样例文件，逐步打印解析、实体识别与遮挡结果，便于定位某一页的异常。
- `inspect_step_outputs.py`：导出 `MaskingService` 各阶段的中间产物（解析块、实体、遮挡信息），支持按 block ID 筛查。
- `export_content_list.py`：读取单个源文件（PDF/DOCX/PPTX/图片），解析成 `content_list`，并保存到 CSV（可选 JSON），用于独立调试实体识别。
- `run_masking_from_csv.py`：从 `export_content_list.py` 导出的 CSV 还原 `content_list`，调用 `DocumentMasker` 运行 Regex+LLM 脱敏逻辑，并输出包含实体与遮挡信息的 JSON。

脚本依赖 `dev_scripts/_paths.py` 中定义的目录常量，会在首次运行时自动创建 `data/dev_outputs/` 与 `data/debug/`。

## 使用方式
```bash
# 先激活虚拟环境
source .venv/bin/activate

# 运行脚本，按需求修改参数
uv run python dev_scripts/debug_pdf_masking.py --file data/samples/sample.pdf

# 导出 content_list 内容
uv run python dev_scripts/export_content_list.py data/samples/sample.pdf \
  --csv data/dev_outputs/sample_content_list.csv \
  --json data/dev_outputs/sample_content_list.json

# 基于 CSV 检查脱敏逻辑
uv run python dev_scripts/run_masking_from_csv.py data/dev_outputs/sample_content_list.csv \
  --json data/dev_outputs/sample_masking_result.json \
  --entities-csv data/dev_outputs/sample_masking_entities.csv
```

脚本输出的文件通常位于 `data/dev_outputs/` 或 `data/debug/`，请在调试结束后手动清理。

## 贡献建议
当脚本变得稳定且可自动化时，请将逻辑迁移到 `tests/` 并改写为 pytest 用例，仅保留探索性或交互式脚本在此目录。
