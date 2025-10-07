"""MaskingService coordinates parsing, masking, and output generation."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

from src.core.file_manager import FileManager
from src.core.logging import RequestLogger
from src.core.metrics import record_mask_request
from src.core.schemas import (
    ApiResponse,
    MaskedBlock,
    MaskingRecord,
    MaskingResult,
    ParsedDocument,
)
from src.data_masking.maskers.document_masker import DocumentMasker
from src.doc_postprocess.core.output_manager import OutputManager
from src.doc_preprocess.core.router import ProcessingRouter

logger = logging.getLogger(__name__)


class MaskingServiceError(Exception):
    """Raised when masking pipeline fails."""


@dataclass
class MaskingServiceResult:
    """Result returned after a successful masking pipeline run."""

    api_response: ApiResponse
    masking_result: MaskingResult
    parsed_document: ParsedDocument
    file_id: str
    output_files: Dict[str, Any]


class MaskingService:
    """High-level service that processes a document through the masking pipeline."""

    def __init__(
        self,
        *,
        file_manager: FileManager,
        document_masker: DocumentMasker,
        processing_router: ProcessingRouter,
        output_manager: OutputManager,
        upload_dir: Path,
        output_dir: Path,
    ) -> None:
        self.file_manager = file_manager
        self.document_masker = document_masker
        self.processing_router = processing_router
        self.output_manager = output_manager
        self.upload_dir = Path(upload_dir)
        self.output_dir = Path(output_dir)

        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    async def process_document(
        self,
        *,
        file_name: str,
        file_bytes: bytes,
        masking_options: Optional[Dict[str, Any]] = None,
        request_logger: Optional[RequestLogger] = None,
    ) -> MaskingServiceResult:
        """Run the full masking workflow and return the generated artefacts."""

        masking_options = masking_options or {}
        file_id: Optional[str] = None
        overall_started = time.perf_counter()

        try:
            file_id, file_path = await self.file_manager.save_file_with_ttl(
                file_bytes, file_name, self.upload_dir
            )

            if request_logger:
                request_logger.log_parsing("start")

            parse_started = time.perf_counter()
            parsed_document = await self.processing_router.route_document(str(file_path))
            parse_duration = time.perf_counter() - parse_started

            if not parsed_document.success:
                raise MaskingServiceError("文档解析失败")

            if request_logger:
                request_logger.log_parsing(
                    "end",
                    duration=round(parse_duration, 3),
                    document_blocks=len(parsed_document.document_blocks),
                    processing_method=parsed_document.document_info.get("processing_method"),
                    text_extraction_confidence=parsed_document.processing_stats.get(
                        "text_extraction_confidence"
                    ),
                )

            if request_logger:
                request_logger.log_ai_masking("start")

            mask_started = time.perf_counter()
            masking_result = self._apply_masking(parsed_document, masking_options)
            mask_duration = time.perf_counter() - mask_started
            masking_result.masking_stats["masking_duration"] = round(mask_duration, 3)

            if request_logger:
                request_logger.log_ai_masking(
                    "end",
                    duration=round(mask_duration, 3),
                    entities_found=masking_result.masking_stats.get("total_entities_found"),
                    entities_masked=masking_result.masking_stats.get("total_entities_masked"),
                    entities_by_type=masking_result.masking_stats.get("entities_by_type", {}),
                )

            if request_logger:
                request_logger.log_result_generation("start")

            output_started = time.perf_counter()
            api_response, output_files = await self._generate_api_response(
                masking_result=masking_result,
                file_id=file_id,
                original_filename=file_name,
            )
            output_duration = time.perf_counter() - output_started

            if request_logger:
                request_logger.log_result_generation(
                    "end",
                    duration=round(output_duration, 3),
                    output_formats=list(output_files.keys()),
                )

            await self.file_manager.update_file_status(file_id, "completed")

            record_mask_request("success", time.perf_counter() - overall_started)

            return MaskingServiceResult(
                api_response=api_response,
                masking_result=masking_result,
                parsed_document=parsed_document,
                file_id=file_id,
                output_files=output_files,
            )

        except MaskingServiceError:
            # Already a service error; make sure uploaded artefacts are cleaned.
            if file_id:
                await self.file_manager.immediate_cleanup(file_id)
            record_mask_request("failed", time.perf_counter() - overall_started)
            raise
        except Exception as exc:  # noqa: BLE001
            if file_id:
                await self.file_manager.immediate_cleanup(file_id)
            logger.exception("Masking pipeline failed")
            record_mask_request("failed", time.perf_counter() - overall_started)
            raise MaskingServiceError(str(exc)) from exc

    def _apply_masking(
        self, parsed_document: ParsedDocument, masking_options: Dict[str, Any]
    ) -> MaskingResult:
        """Convert parsed blocks to masking schema and run the masker."""

        content_list = []
        for block in parsed_document.document_blocks:
            item = {
                "type": block.block_type,
                "content": block.content,
                "level": block.level,
                "processing_type": block.processing_type,
                "block_id": block.block_id,
            }
            if block.coordinates:
                item["coordinates"] = block.coordinates
            if block.metadata:
                item["metadata"] = block.metadata
            content_list.append(item)

        _ = masking_options  # reserved for future use
        mask_result = self.document_masker.mask_document(content_list)

        if not mask_result.get("success", False):
            raise MaskingServiceError(mask_result.get("message", "脱敏处理失败"))

        # 如果是DOCX文件，则准备DOCX原始文档的更新
        if parsed_document.document_info.get("processing_method") == "docx":
            self._prepare_docx_native_update(parsed_document, mask_result)
        elif parsed_document.document_info.get("processing_method") == "pptx":
            self._prepare_pptx_native_update(parsed_document, mask_result)

        block_entities: Dict[str, list] = {}
        for entity_id, entity_info in mask_result.get("masking_info", {}).items():
            block_id = entity_info.get("block_id")
            block_entities.setdefault(block_id, []).append(entity_id)

        masked_blocks = []
        masking_records = []

        original_blocks = parsed_document.document_blocks
        masked_content_list = mask_result.get("masked_content_list", [])

        for index, masked_content in enumerate(masked_content_list):
            try:
                original_block = original_blocks[index]
            except IndexError as exc:  # pragma: no cover - defensive programming
                raise MaskingServiceError("脱敏结果与解析结果长度不匹配") from exc

            entities = masked_content.get("entities", [])
            masked_block = MaskedBlock(
                block_id=original_block.block_id,
                block_type=original_block.block_type,
                processing_type=original_block.processing_type,
                coordinates=original_block.coordinates,
                confidence=original_block.confidence,
                metadata=original_block.metadata,
                masked_content=masked_content.get("content", ""),
                has_sensitive_data=bool(entities),
                entities_in_block=block_entities.get(original_block.block_id, []),
                original_content=original_block.content,
            )
            masked_blocks.append(masked_block)

        for entity_id, entity_info in mask_result.get("masking_info", {}).items():
            record = MaskingRecord(
                entity_id=entity_id,
                entity_type=entity_info.get("entity_type", ""),
                block_id=entity_info.get("block_id", ""),
                original_text=entity_info.get("original_text", ""),
                masked_text=entity_info.get("masked_text", ""),
                confidence=entity_info.get("confidence", 1.0),
                masking_rule=entity_info.get("masking_rule", "default"),
            )
            masking_records.append(record)

        stats = {
            "total_entities_found": mask_result.get("total_entities", 0),
            "total_entities_masked": mask_result.get("total_entities", 0),
            "entities_by_type": {},
            "blocks_processed": len(content_list),
            "blocks_modified": sum(1 for block in masked_blocks if block.has_sensitive_data),
            "masking_duration": 0.0,
        }

        for record in masking_records:
            entity_type = record.entity_type or "unknown"
            stats["entities_by_type"][entity_type] = (
                stats["entities_by_type"].get(entity_type, 0) + 1
            )

        return MaskingResult(
            success=True,
            masked_blocks=masked_blocks,
            masking_records=masking_records,
            masking_stats=stats,
            document_info=parsed_document.document_info,
        )

    def _prepare_docx_native_update(
        self,
        parsed_document: ParsedDocument,
        mask_result: Dict[str, Any],
    ) -> None:
        """Collect masked text for DOCX runs so the native writer can update the original docx file."""

        run_metadata = parsed_document.document_info.get("docx_runs", [])
        masked_content_list = mask_result.get("masked_content_list", [])

        docx_updates: list[Dict[str, Any]] = []

        # 建立 block_id -> masked_item 的映射，避免索引错位
        masked_by_block: Dict[str, Dict[str, Any]] = {
            item.get("block_id", ""): item
            for item in masked_content_list
            if item.get("block_id")
        }

        for block in parsed_document.document_blocks:
            run_index = (block.metadata or {}).get("run_index")
            if run_index is None:
                continue

            masked_item = masked_by_block.get(block.block_id)
            if not masked_item:
                continue

            if isinstance(run_metadata, dict):
                run_info = run_metadata.get(run_index)
            elif isinstance(run_metadata, list):
                run_info = run_metadata[run_index] if run_index < len(run_metadata) else None
            else:
                run_info = None

            if not run_info:
                continue

            docx_updates.append(
                {
                    "run_index": run_index,
                    "content": masked_item.get("content", ""),
                }
            )

        parsed_document.document_info["docx_masked_content"] = docx_updates

    def _prepare_pptx_native_update(
        self,
        parsed_document: ParsedDocument,
        mask_result: Dict[str, Any],
    ) -> None:
        """Collect masked text for PPTX runs so the native writer can update the original pptx file."""

        run_metadata = parsed_document.document_info.get("pptx_runs", {})
        masked_content_list = mask_result.get("masked_content_list", [])

        pptx_updates: list[Dict[str, Any]] = []

        for index, masked_item in enumerate(masked_content_list):
            if index >= len(parsed_document.document_blocks):
                break

            block = parsed_document.document_blocks[index]
            run_index = (block.metadata or {}).get("run_index")
            if run_index is None:
                continue

            if isinstance(run_metadata, dict):
                run_info = run_metadata.get(run_index)
            elif isinstance(run_metadata, list):
                run_info = run_metadata[run_index] if run_index < len(run_metadata) else None
            else:
                run_info = None

            if run_info is None:
                continue

            pptx_updates.append({
                "run_index": run_index,
                "content": masked_item.get("content", ""),
            })

        parsed_document.document_info["pptx_masked_content"] = pptx_updates

    async def _generate_api_response(
        self,
        *,
        masking_result: MaskingResult,
        file_id: str,
        original_filename: str,
    ) -> tuple[ApiResponse, Dict[str, Any]]:
        """Generate API response payload after masking."""

        output_files = self.output_manager.generate_outputs(
            masking_result, file_id, original_filename
        )

        download_urls = self._build_download_urls(output_files)

        file_info = await self.file_manager.get_file_info(file_id)
        masked_content = ""
        document_type = output_files.get("document_type", "markdown")

        if "masked_document" in output_files:
            try:
                if document_type == "image":
                    masked_content = (
                        "图像文件路径: "
                        + output_files.get(
                            "output_path", output_files.get("masked_document", "")
                        )
                    )
                elif document_type == "pdf":
                    file_path = output_files.get(
                        "output_path", output_files.get("masked_document", "")
                    )
                    masked_content = f"PDF文件已生成: {file_path}"
                elif document_type == "docx":
                    file_path = output_files.get(
                        "output_path", output_files.get("masked_document", "")
                    )
                    masked_content = f"DOCX文件已生成: {file_path}"
                else:
                    file_path = output_files.get(
                        "output_path", output_files.get("masked_document", "")
                    )
                    with open(file_path, "r", encoding="utf-8") as handle:
                        masked_content = handle.read()
            except Exception as exc:  # noqa: BLE001
                logger.warning("读取脱敏文档失败: %s", exc)
        else:
            logger.warning("输出文件中没有 masked_document 字段")

        response_data = {
            "masked_document": masked_content,
            "document_type": document_type,
            "masking_info": {
                record.entity_id: record.to_dict()
                for record in masking_result.masking_records
            },
            "processing_report": (
                f"成功处理 {len(masking_result.masked_blocks)} 个文档块，"
                f"发现并脱敏 {len(masking_result.masking_records)} 个敏感实体 "
                f"(处理类型: {document_type})"
            ),
            "statistics": {
                "total_entities_masked": masking_result.masking_stats.get(
                    "total_entities_masked", 0
                ),
                "processing_time": masking_result.masking_stats.get(
                    "masking_duration", 0.0
                ),
                "document_pages": masking_result.document_info.get("total_pages", 1),
                "entities_by_type": masking_result.masking_stats.get(
                    "entities_by_type", {}
                ),
                "processing_method": masking_result.document_info.get(
                    "processing_method", "unknown"
                ),
            },
            "file_info": {
                "expires_at": file_info["expires_at"] if file_info else "",
                "expires_in_minutes": (
                    file_info["expires_in_seconds"] // 60 if file_info else 0
                ),
                "output_files": output_files,
                "download_urls": download_urls,
            },
        }

        api_response = ApiResponse(
            success=True,
            message="文档脱敏成功",
            data=response_data,
            warnings=masking_result.warnings,
        )

        return api_response, output_files

    def _build_download_urls(self, output_files: Dict[str, Any]) -> Dict[str, str]:
        """Construct download URLs scoped to the outputs directory."""

        download_urls: Dict[str, str] = {}

        def register(alias: str, *candidate_keys: str) -> None:
            for key in candidate_keys:
                value = output_files.get(key)
                if not value:
                    continue

                value_path = Path(value)
                try:
                    relative_path = value_path.resolve().relative_to(self.output_dir.resolve())
                except ValueError:
                    logger.warning("跳过不可下载的输出文件: %s", value_path)
                    continue

                download_urls[alias] = f"/download/{relative_path.as_posix()}"
                return

        register("masked_document", "masked_document_path", "output_path", "masked_document")
        register("markdown_document", "markdown_document_path", "markdown_document")
        register("mask_report", "mask_report_path", "mask_report")
        register("statistics", "statistics_path", "statistics")

        if "mask_report" in download_urls and "report" not in download_urls:
            download_urls["report"] = download_urls["mask_report"]

        return download_urls
