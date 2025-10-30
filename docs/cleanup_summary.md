# Code Cleanup Summary

## 近期整理（2024-05）
- 📦 依赖维护：保留 `pyproject.toml` 与 `requirements.txt` 中的原始依赖集合，确保 `docker compose` 与现有部署脚本保持兼容。
- ⚙️ 配置示例更新：`env.example` 精简为当前 `AppSettings` 和 LLM 抽取所需的变量，并补充 LLM 日志目录。
- 📚 文档校准：`README.md`、`CLAUDE.md`、`REPO_WIKI.md` 等文件纠正了 `/mask` API 路径说明，并补充容器化启动示例。
- 🛠️ 安装脚本：`scripts/install.sh` 重新聚焦于虚拟环境创建、依赖安装与目录初始化，移除无效的测试入口。
- 🧭 开发脚本指引：`dev_scripts/README.md` 列出了仍在使用的调试脚本，去除了不存在的样例。
- 🧹 图像 OCR 清理：移除仅用于调试的 `CoordinateVisualizer`，并精简 `PaddleOCRImageParser` 依赖链，减少部署体积。

## 历史记录

### 已删除的文件

#### 1. `src/data_masking/intelligent_entity_detector.py`
- **Lines**: 255
- **Reason**: Never imported or used anywhere in the codebase
- **Class**: `IntelligentEntityDetector`
- **Status**: ✅ Deleted

### 删除的 `document_masker.py` 方法

#### 1. `_process_text_block_group()` (Lines 468-584)
- **Lines**: ~117
- **Reason**: Old implementation, never called by new `mask_document()` method
- **Purpose**: Processed grouped text blocks using old workflow
- **Status**: ✅ Deleted

#### 2. `_process_text_block()` (Lines 587-645)
- **Lines**: ~59
- **Reason**: Old implementation, never called by new `mask_document()` method
- **Purpose**: Processed single text block using old workflow
- **Dependencies**: Called `DataMasker.mask_text()` internally
- **Status**: ✅ Deleted

#### 3. `_process_image_block()` (Lines 649-730)
- **Lines**: ~82
- **Reason**: Old implementation, never called by new `mask_document()` method
- **Purpose**: Processed image blocks using old workflow
- **Status**: ✅ Deleted

### 删除统计

- **intelligent_entity_detector.py**: 255 lines
- **document_masker.py methods**: ~258 lines
- **Total**: ~513 lines of unused code

### 新实现说明

The new `mask_document()` method uses:
- `_two_stage_entity_detection()` - Two-stage regex + LLM detection
- `_extract_entities_direct_llm()` - Direct LLM call without segmentation
- Direct access to extractors via `self.data_masker.entity_extractor.regex_extractor` and `.llm_extractor`

### 待后续清理

In `entity_extractors.py`:

The old segmentation methods are still used by `CombinedEntityExtractor` and `DataMasker`:

- `LLMEntityExtractor.extract_entities()`
- `LLMEntityExtractor.extract_entities_for_blocks()`
- `LLMEntityExtractor._split_text()`
- `LLMEntityExtractor._split_blocks()`
- And all related helper methods (~400-500 lines)

These cannot be deleted yet because `DataMasker.mask_text()` still calls `CombinedEntityExtractor.extract_entities()`.

### 影响评估

- ✅ No breaking changes - deleted code was not in use
- ✅ Cleaner codebase with less confusion
- ✅ ~513 lines removed
- ✅ Easier maintenance going forward

### 下一步建议（可选）

If you want to clean up more:

1. Verify all calls to `DataMasker.mask_text()` are migrated to new flow
2. Remove `CombinedEntityExtractor.extract_entities()` and `extract_entities_for_blocks()`
3. Remove old `LLMEntityExtractor` segmentation methods
4. Simplify `CombinedEntityExtractor` to just be a configuration/container class

This would remove an additional ~400-500 lines.

