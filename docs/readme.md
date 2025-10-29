# Tuomin 文档脱敏流程概览

本文档概述服务的主要流水线，并列出关键模块以便在代码中快速定位。

## 总体流程
1. **文件接收**：`src/api/endpoints.py`/`src/web_app.py` 通过 FastAPI 接收上传文件，并将元信息交给 `MaskingService`。
2. **存储与调度**：`src/core/file_manager.FileManager` 负责临时保存文件、生成唯一 ID，并启动异步清理任务。
3. **文档解析**：`src/doc_preprocess/core/router.ProcessingRouter` 根据扩展名与质量评分选择 `layout_pdf`、`paddle_ocr`、`docling` 或 Office 解析器，返回结构化的 `ParsedDocument`。
4. **实体检测**：`src/data_masking/maskers/document_masker.DocumentMasker` 将解析结果拆分为文本块，调用 `RegexEntityExtractor` 与 `LLMEntityExtractor` 组合识别敏感字段。
5. **脱敏执行**：`src/data_masking/maskers/data_masker.DataMasker` 依据实体位置生成替换标记，并将结果写入 `MaskingResult`。
6. **结果产出**：`src/doc_postprocess/core/output_manager.OutputManager` 调用各格式生成器（PDF/DOCX/PPTX/图片）写回遮挡后的文档，并整理下载链接。
7. **响应与日志**：`MaskingService.process_document` 汇总输出、记录统计信息，同时 `src/core/logging` 输出结构化日志、`src/core/metrics` 更新 Prometheus 指标。

## 关键组件
- **解析管线**：
  - `src/doc_preprocess/pdf/layout_pdf.py`：基于 PyMuPDF 的主流程，输出带坐标的文本块与图像。
  - `src/doc_preprocess/pdf/paddle_ocr.py`：当页面文本缺失时调用 Paddle OCR。
  - `src/doc_preprocess/pdf/docling.py`：通过 Docling HTTP API 获得结构化内容。
  - `src/doc_preprocess/image/ocr_parser.py`：直接调用 Paddle OCR HTTP 服务解析图片文档，已移除旧版坐标可视化依赖。
  - `src/doc_preprocess/docx/pptx/...`：分别负责 DOCX/PPTX 结构提取与图片 OCR。
- **脱敏逻辑**：
  - `src/data_masking/entity_extractors.RegexEntityExtractor`：维护高置信正则模式并归一化结果。
  - `src/data_masking/entity_extractors.LLMEntityExtractor`：基于 HTTP/兼容 OpenAI 的接口调用 LLM 识别补充实体。
  - `src/data_masking/maskers/change_tracker.py`：记录脱敏历史与统计，用于审计或报告。
- **输出生成**：
  - `src/doc_postprocess/pdf/mask_mapper.py` 与 `src/doc_postprocess/pdf/generator.py`：负责将遮挡区域映射回 PDF。
  - `src/doc_postprocess/docx/native_writer.py`、`src/doc_postprocess/pptx/native_writer.py`：在原始 Office 文档中写回遮挡文本。
  - `src/doc_postprocess/image/generator.py`：根据 OCR 坐标生成图像遮挡效果。

## 依赖与扩展点
- **外部服务**：Docling 与 Paddle OCR 的地址和密钥通过 `AppSettings` 注入。
- **LLM 集成**：`MASKING_LLM_*` 环境变量控制 endpoint、并发、日志目录；缺失时自动退化为纯规则模式。
- **输出扩展**：若新增文档类型，可在 `doc_preprocess`、`doc_postprocess` 下各自实现解析与写回模块，并在 `ProcessingRouter`/`OutputManager` 中注册。

更多结构化信息请参考 [`REPO_WIKI.md`](../REPO_WIKI.md)。
