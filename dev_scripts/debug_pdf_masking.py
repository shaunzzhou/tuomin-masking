#!/usr/bin/env python3
"""
工具脚本：快速定位 PDF 脱敏遮挡坐标问题。

用法示例：
  python dev_scripts/debug_pdf_masking.py debug_page_1.pdf \
      --search "13812345678" \
      --replace "13812345678=***********" \
      --save-masked --file-id table_debug --output-dir data/dev_outputs

脚本会：
  1. 使用 LayoutPDFParser 解析 PDF 并显示匹配 block 的关键信息；
  2. 根据 --replace 规则模拟脱敏后的文本，并调用 apply_mask_regions 生成遮挡坐标；
  3. 可选地将遮挡结果写回原始 PDF，只覆盖有遮挡的 block；
  4. 输出诊断信息（bbox、char spans、mask region 等），便于定位错乱环节。

注意：脚本不会修改原文件；若提供 --save-masked，会在指定目录输出新 PDF。
"""

from __future__ import annotations

import argparse
import json
import textwrap
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

import fitz  # PyMuPDF

from src.core.schemas import MaskedBlock, MaskingResult
from src.doc_postprocess.pdf.generator import PDFGenerator
from src.doc_postprocess.pdf import mask_mapper
from src.doc_postprocess.pdf.mask_mapper import apply_mask_regions
from src.doc_preprocess.pdf.layout_pdf import LayoutPDFParser


def parse_replacements(values: Iterable[str]) -> List[Tuple[str, str]]:
    """Parse CLI replacements of the form 'pattern=replacement'."""
    replacements: List[Tuple[str, str]] = []
    for item in values:
        if "=" not in item:
            raise argparse.ArgumentTypeError(f"替换规则必须使用 pattern=replacement 形式: {item}")
        before, after = item.split("=", 1)
        if not before:
            raise argparse.ArgumentTypeError(f"替换规则缺少原始文本: {item}")
        replacements.append((before, after))
    return replacements


def summarize_block(block, highlight: str | None = None) -> str:
    """Return a formatted summary of the document block."""
    page = block.coordinates.get("page") if block.coordinates else None
    spans = (block.metadata or {}).get("spans") or []
    char_spans = (block.metadata or {}).get("char_spans") or []
    metadata = block.metadata or {}
    content_preview = block.content.strip().replace("\n", "\\n")
    if len(content_preview) > 120:
        content_preview = content_preview[:117] + "..."
    if highlight:
        content_preview = content_preview.replace(highlight, f"[{highlight}]")

    summary = [
        f"- block_id: {block.block_id}",
        f"  page: {page}",
        f"  processing_type: {block.processing_type}",
        f"  span_count: {len(spans)}, char_span_count: {len(char_spans)}",
        f"  coordinates: {block.coordinates}",
        f"  content: {content_preview}",
    ]
    if metadata.get("is_table"):
        table_cells = metadata.get("table_cells") or []
        table_rows = metadata.get("table_rows") or []
        summary.append(
            "  table: rows=%s, cells=%s, header=%s"
            % (
                len(table_rows),
                len(table_cells),
                bool(metadata.get("table_header")),
            )
        )
    return "\n".join(summary)


def build_masked_block(block, replacements: List[Tuple[str, str]]) -> MaskedBlock | None:
    """Construct a MaskedBlock if any replacement applies; otherwise return None."""
    masked_text = block.content
    modified = False
    for before, after in replacements:
        if before in masked_text:
            masked_text = masked_text.replace(before, after)
            modified = True
    if not modified:
        return None

    return MaskedBlock(
        block_id=block.block_id,
        block_type=block.block_type,
        processing_type=block.processing_type,
        coordinates=block.coordinates,
        confidence=block.confidence,
        metadata=block.metadata,
        masked_content=masked_text,
        has_sensitive_data=True,
        entities_in_block=[],
        original_content=block.content,
        mask_regions=[],
    )


def dump_mask_regions(masked_block: MaskedBlock) -> str:
    """Return readable representation of generated mask regions."""
    regions = []
    for idx, region in enumerate(masked_block.mask_regions, start=1):
        data = textwrap.indent(json.dumps(region, ensure_ascii=False, indent=2), prefix="    ")
        regions.append(f"  region[{idx}]:\n{data}")
    return "\n".join(regions) if regions else "  (no mask regions)"


def save_masked_pdf(
    masking_result: MaskingResult,
    output_dir: Path,
    file_id: str,
    original_filename: str,
) -> Path:
    """Generate a masked PDF using inline redaction."""
    generator = PDFGenerator(output_dir)
    output_path = generator.generate(
        masking_result=masking_result,
        file_id=file_id,
        original_filename=original_filename,
    )
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(description="诊断 PDF 脱敏遮挡的辅助脚本")
    parser.add_argument("pdf", type=Path, help="需要分析的 PDF 路径")
    parser.add_argument(
        "--search",
        action="append",
        default=[],
        help="筛选包含指定文本的 block。可重复使用。",
    )
    parser.add_argument(
        "--replace",
        action="append",
        default=[],
        metavar="TEXT=MASKED",
        help="模拟脱敏替换规则。格式：原始=替换，可重复使用。",
    )
    parser.add_argument(
        "--show-char-spans",
        action="store_true",
        help="打印匹配 block 的 char_spans 详细信息。",
    )
    parser.add_argument(
        "--save-masked",
        action="store_true",
        help="基于生成的遮挡坐标写出新的 PDF（仅对 --replace 生效的 block）。",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/dev_outputs"),
        help="保存脱敏 PDF 的目录（默认 data/dev_outputs）。",
    )
    parser.add_argument(
        "--file-id",
        type=str,
        default="diagnostic",
        help="输出 PDF 使用的文件 ID（默认 diagnostic）。",
    )
    parser.add_argument(
        "--dump-diagnostics",
        type=Path,
        help="把 mask_mapper 的诊断日志写入 JSON 文件。",
    )
    parser.add_argument(
        "--dump-page-blocks",
        type=int,
        nargs="+",
        metavar="PAGE",
        help="输出指定页（1-based）的 PyMuPDF blocks 概览，可多页。",
    )
    parser.add_argument(
        "--output-text",
        type=Path,
        help="将文本输出写入文件（默认仅打印控制台）。",
    )
    parser.add_argument(
        "--no-stdout",
        action="store_true",
        help="禁止控制台输出，仅写入 --output-text 指定的文件。",
    )
    args = parser.parse_args()

    pdf_path = args.pdf.resolve()
    if not pdf_path.exists():
        raise SystemExit(f"PDF 文件不存在: {pdf_path}")

    output_handle = None
    if args.output_text:
        output_path = args.output_text.resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_handle = output_path.open("w", encoding="utf-8")

    def emit(message: str = "") -> None:
        if output_handle:
            output_handle.write(f"{message}\n")
        if not args.no_stdout:
            print(message)

    parser_obj = LayoutPDFParser()
    parsed_document = parser_obj.parse_document(str(pdf_path))
    emit(f"解析完成: {len(parsed_document.document_blocks)} blocks, file={pdf_path.name}")

    if args.dump_page_blocks:
        doc = fitz.open(pdf_path)
        try:
            for page_no in args.dump_page_blocks:
                page_index = page_no - 1
                if page_index < 0 or page_index >= doc.page_count:
                    emit(f"[dump-page-blocks] 页面 {page_no} 超出范围（共 {doc.page_count} 页）")
                    continue
                page = doc.load_page(page_index)
                page_dict = page.get_text("dict") or {}
                blocks = page_dict.get("blocks", []) or []
                emit(f"\n--- Page {page_no} blocks ({len(blocks)}) ---")
                for block_idx, block in enumerate(blocks):
                    block_type = block.get("type")
                    bbox = block.get("bbox")
                    lines = block.get("lines") or []
                    sample_fragments: List[str] = []
                    if block_type == 0:
                        for line in lines:
                            for span in line.get("spans", []):
                                text = (span.get("text") or "").strip()
                                if text:
                                    sample_fragments.append(text)
                                if len(" ".join(sample_fragments)) > 80:
                                    break
                            if len(" ".join(sample_fragments)) > 80:
                                break
                    sample = " ".join(sample_fragments)
                    emit(
                        f"  block[{block_idx}] type={block_type} bbox={bbox} "
                        f"lines={len(lines)} sample={sample!r}"
                    )
        finally:
            doc.close()
        emit()

    # Filter blocks by search text if provided.
    targets = []
    search_terms = args.search or []
    for block in parsed_document.document_blocks:
        if search_terms:
            if any(term in block.content for term in search_terms):
                targets.append(block)
        else:
            targets.append(block)

    if search_terms:
        emit(f"匹配到 {len(targets)} 个包含搜索文本的 block:")
    else:
        emit(f"未指定 --search，展示全部 {len(targets)} 个 block（仅输出前 10 个）:")
        targets = targets

    for block in targets:
        emit(summarize_block(block, highlight=search_terms[0] if search_terms else None))
        if args.show_char_spans:
            char_spans = (block.metadata or {}).get("char_spans") or []
            emit("  char_spans:")
            for idx, char in enumerate(char_spans[:30], start=1):
                emit(f"    {idx:02d}: {char}")
            if len(char_spans) > 30:
                emit(f"    ... 共 {len(char_spans)} 个字符坐标")
        emit()

    replacements = parse_replacements(args.replace)
    if not replacements:
        emit("未提供 --replace，脚本到此结束。")
        if output_handle:
            output_handle.close()
        return

    masked_blocks: List[MaskedBlock] = []
    for block in parsed_document.document_blocks:
        masked_block = build_masked_block(block, replacements)
        if masked_block:
            masked_blocks.append(masked_block)

    if not masked_blocks:
        emit("替换规则未生效，未生成任何 MaskedBlock。请检查 --replace 参数。")
        if output_handle:
            output_handle.close()
        return

    emit(f"替换后共有 {len(masked_blocks)} 个 block 发生变化，开始生成遮挡区域...")
    mask_mapper._DIAGNOSTIC_RECORDS.clear()
    apply_mask_regions(parsed_document.document_blocks, masked_blocks)

    for masked_block in masked_blocks:
        emit(f"MaskedBlock: {masked_block.block_id}")
        emit(dump_mask_regions(masked_block) or "  (no mask regions)")
        emit()

    if args.dump_diagnostics:
        diagnostics_path = args.dump_diagnostics
        diagnostics_path.parent.mkdir(parents=True, exist_ok=True)
        with diagnostics_path.open("w", encoding="utf-8") as fh:
            json.dump(mask_mapper._DIAGNOSTIC_RECORDS, fh, ensure_ascii=False, indent=2)
        emit(f"诊断信息已保存: {diagnostics_path}")

    if not args.save_masked:
        emit("未指定 --save-masked，不写出新的 PDF。")
        if output_handle:
            output_handle.close()
        return

    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    masking_result = MaskingResult(
        success=True,
        masked_blocks=masked_blocks,
        masking_records=[],
        masking_stats={"generated_by": "debug_pdf_masking.py"},
        document_info=dict(parsed_document.document_info),
    )

    output_path = save_masked_pdf(
        masking_result=masking_result,
        output_dir=output_dir,
        file_id=args.file_id,
        original_filename=pdf_path.name,
    )
    emit(f"脱敏 PDF 已生成: {output_path}")

    if output_handle:
        output_handle.close()


if __name__ == "__main__":
    main()
