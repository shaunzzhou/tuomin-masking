# PDF 脱敏流程改造计划

最后更新：2024-XX-XX  
负责人：Codex × Nigel 协作草案

---

## 背景现状

- **解析阶段 (`doc_preprocess`)**  
  - 现有 Docling / PaddleOCR / magic-pdf 等解析器均将 PDF 内容转换成纯文本块（Markdown 风格），`DocumentBlock` 里只保留 `content` 字符串与少量元数据。  
  - 版式、字体、坐标等几乎完全丢失。

- **脱敏阶段 (`data_masking`)**  
  - `DocumentMasker` 依赖 `content` 做整段文本替换（NER + 规则），输出新的 `masked_content`。  
  - 逻辑设计为“纯文本双轨”，并没有依赖坐标或版式信息。

- **后处理阶段 (`doc_postprocess`)**  
  - `PDFGenerator` 使用 ReportLab 重新排版生成新的 PDF，文本内容正确但原版式丢失。

> 结论：当前流水线无法保留原版式，也无法在用户确认后对原 PDF 做局部遮挡。

---

## 改造目标

1. **保持 DocumentMasker 的文本替换逻辑不变**。  
2. **保留原 PDF 版式**：脱敏后的 PDF 以原件为基底，仅对敏感词区域遮挡或替换。  
3. **支持交互式确认**：在执行遮挡之前，用户可查看候选实体列表，手动选择/新增/忽略后再执行。
4. **兼容混排页面**：同一页既可能含文字又可能含嵌入图片，管线需要同时处理两种遮挡方式。

---

## 分阶段实施方案

### 阶段 1：解析层增加坐标信息 ✅

- **新增 PyMuPDF 解析器**：输出 `DocumentBlock` 时携带：
  - `page_index`：页码；
  - `spans`：词级 / 行级信息 `{text, start, end, bbox, font, color}`；
  - 对嵌入图片保留 `image_bbox`、`xref`、原始尺寸以及 OCR 结果（若有），OCR span 包含 PDF 坐标与像素坐标。
- **Schema 调整**：
  - `DocumentBlock` 继续包含 `content`，以兼容 DocumentMasker；
  - 新增 `metadata["spans"]`、`metadata["page_index"]`、`metadata["images"]`、`metadata["ocr_spans"]` 等字段；
  - `ParsedDocument.document_info` 中记录 `original_pdf_path` 与 `page_count`。
- **Router**：支持 layout-aware 模式，确保解析结果同时满足文本脱敏与坐标还原的下游需求。

### 阶段 2：坐标映射与差异分析 ✅

- **Diff 映射器**（新模块，如 `src/doc_postprocess/pdf/mask_mapper.py`）：
  - 输入：原始 `DocumentBlock` + 对应 `MaskedBlock`；
  - 输出：`[{page_index, quads/bboxes, replacement_text}]`（文本块），以及 `[{page_index, image_xref, pixel_bbox}]`（图像块）；
  - 做法：`original_content` vs `masked_content` 做 diff（可复用 `ChangeTracker`），结合 `spans` 定位敏感词坐标。
- **MaskingResult 扩展**：
  - 在 `masked_blocks` 或新增 `mask_regions`，存储 `{page, bbox, replacement}`（文字）与 `{page, image_xref, pixel_bbox}`（图片）；
  - 保留原脱敏统计字段不变。

### 阶段 3：版式保留的 PDF 输出 ✅

- **`PDFGenerator` 增强**：
  - 若 `mask_regions` 存在 → 打开 `original_pdf_path`：
    - 文本块：按区域调用 PyMuPDF `add_redact_annot` / `insert_textbox` 覆盖成 `***`；
    - 图像块：参考 `notebooks/pymupdf_experiments.ipynb`，使用 `fitz.Pixmap` + Pillow 修改像素，再 `replace_image` 写回；
  - 若坐标缺失（回退情况）→ 继续使用现有 ReportLab 逻辑保持兼容。

## 依赖与风险

- PyMuPDF 版本需统一（已在项目中使用 1.24.x）。  
- 解析阶段可能需要缓存大量坐标，注意内存管理。  
- Diff Mapping 对复杂标点/空格敏感，要考虑 Unicode 正规化。  
- OCR 输出的像素坐标与 PDF 坐标转换必须准确（涉及旋转、缩放）。
- 用户前端交互引入新功能，需要设计权限/审计（例如保存操作日志）。

---

## 下一步

1. **原型验证**：利用 Notebook demo 提取 `spans` + diff → 坐标遮挡，确保流程可行。  
2. **Schema 草案**：整理 `DocumentBlock` 新字段、`MaskingResult` 中 `mask_regions` 结构。  
3. **任务拆分**：编码、API、前端、测试分别排期。  
4. **实施 & 回归**：专注阶段 1–3 的实现与验证，保证兼容旧流程。

---

> 更新：已去除 legacy `magic_pdf` 回退路径，PDF 解析顺序固定为 PyMuPDF → PaddleOCR → Docling。

> 如需调整或补充，请在此文档更新时间与概要，以保证团队同步。
