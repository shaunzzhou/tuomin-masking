# 脱敏流程策略

本文件记录目前线上使用的脱敏策略，以及继续演进时需要关注的要点。

## 背景
- 早期版本依赖通用 NER 模型（ModelScope 等），维护成本高且召回不稳定，现已完全移除。
- 现有实现以「正则规则 + LLM 辅助」为核心，正则覆盖高置信格式，LLM 负责复杂场景补充。
- 所有实体都会在 `masking_info` 中保留 `detected_by` 字段，方便审计与误报分析。

## 当前架构
```
解析输出（ParsedDocument）
   │
   ├─▶ RegexEntityExtractor  —— 命中手机号、身份证、邮件、金额、地址等高置信模式
   │
   ├─▶ LLMEntityExtractor    —— 对长段落并发调用 LLM，补充人名、机构名、业务字段
   │
   ├─▶ 实体合并去重         —— 依据 (start, end, text) 去重，同时标注来源
   │
   └─▶ DataMasker.mask_text  —— 逆序替换，生成 `masking_token`，写入 `MaskingChangeTracker`
```

## 规则命中
- 正则模式定义在 `src/data_masking/entity_extractors.py` 的 `_default_regex_patterns()` 中。
- 规则按照类别维护（联系方式、证件、账号、URL/IP 等），每条规则包含标签、置信度与描述。
- 对于带关键字的字段（如“身份证号：”）优先命中；对于自由文本，依赖格式识别。
- 常见的弱点：地址/姓名需要按业务场景补充关键字，可在 `PUNCTUATION_VARIANTS` 与 `ADDRESS_TRIM_KEYWORDS` 中扩展。

## LLM 抽取
- 通过 `MASKING_LLM_*` 环境变量配置 endpoint、模型、并发与 Prompt。
- 文本会自动分段，多线程并发请求；若未配置 endpoint 与模型则跳过 LLM。
- LLM 返回的实体若不含 start/end，会在块内通过 `_align_entity_in_block` 回溯定位，未命中则丢弃。
- 支持将识别记录写入 `logs/llm_entities/`，用于后续复盘（需设置 `MASKING_LLM_ENTITY_LOG=1`）。

## 脱敏执行
- `DataMasker.mask_text_with_entities` 会逆序替换实体，生成与原文长度一致的 `*` 占位符。
- 所有实体信息（原文、位置、置信度、来源等）会写入 `masking_info`，并由 `MaskingChangeTracker` 持久化审计记录。
- `DocumentMasker` 在处理 DOCX/PPTX 时会额外收集 run 信息，供 `native_writer` 更新原生文档。

## 度量与调优
- 统计指标记录于 `MaskingResult.masking_stats`，并通过 `/metrics` 暴露请求量、遮挡实体数量等数据。
- 若规则误报，可在 `_default_regex_patterns` 中调整表达式或置信度，并编写样例用于手动验证。
- 若 LLM 召回不足，可在 prompt 中给出更多示例，或将文本按业务段落（例如“收款信息”）进行预分类。

## 后续方向
1. 为常见业务文档补充定制关键字库（如医疗、合同、财务）。
2. 对 LLM 输出建立缓存（按段落哈希），降低重复调用成本。
3. 将 `masking_info` 导出为结构化报告，辅助合规审核。
4. 继续完善字符级图像遮挡，减少 OCR 不准导致的漏遮挡。
