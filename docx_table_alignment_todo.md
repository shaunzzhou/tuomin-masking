# DOCX 表格结构 TODO

1. **聚合 run 为表格单元格**  
   - 依据 `docx_runs` 中的 `table_index / row_index / cell_index` 将同一单元格的 run 文本拼接。  
   - 生成与 PDF 对齐的结构（`table_cells`, `table_rows`, `cell_id`, `start/end`, `run_indices`）。

2. **输出统一的 table block 或 metadata**  
   - 在 `ParsedDocument` 中新增 table block，或在 `document_info` 写入 `docx_tables`。  
   - 确保原有 run block 仍保留，以便原位写回。

3. **与遮挡流水线对接**  
   - 根据 `cell_id`/`run_indices` 在 LLM 返回后更新 DOCX run 文本。  
   - 为后续 mask mapper/输出阶段定义统一的数据访问接口。

4. **调试工具支持**  
   - 更新 dev 脚本，能打印 DOCX 表格结构，方便和 PDF 输出对比。
