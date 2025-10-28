#!/usr/bin/env python3
"""
输出检查脚本：显示从 preprocess 到 postprocess 每一步的实际输出内容

用法：
    python dev_scripts/inspect_step_outputs.py

这个脚本会：
1. 显示 PDF 解析的输出 (ParsedDocument)
2. 显示数据转换的输出 (content_list)  
3. 显示实体识别的输出 (entities)
4. 显示文档脱敏的输出 (mask_result)
5. 显示数据重建的输出 (MaskedBlock)
6. 显示坐标映射的输出 (mask_regions)

每一步都会打印详细的数据结构，让你看到实际的输出内容。
"""

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Dict, Any, List
import pprint

# 添加项目根目录到路径
import sys
project_root = Path(__file__).parent.parent
sys.path.append(str(project_root))

# 手动加载 .env 文件
def load_env_file():
    """手动加载 .env 文件"""
    env_file = project_root / '.env'
    if env_file.exists():
        print(f"📁 加载环境变量: {env_file}")
        with open(env_file, 'r') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    key, value = line.split('=', 1)
                    key = key.strip()
                    value = value.strip().strip('"').strip("'")  # 去除引号
                    os.environ[key] = value
        return True
    else:
        print(f"⚠️  未找到 .env 文件: {env_file}")
        return False

# 加载环境变量
load_env_file()

from src.doc_preprocess.pdf.layout_pdf import LayoutPDFParser
from src.data_masking.maskers.document_masker import DocumentMasker
from src.doc_postprocess.pdf.mask_mapper import apply_mask_regions
from src.core.schemas import ParsedDocument, DocumentBlock, MaskedBlock


class OutputInspector:
    """检查每一步的输出内容"""
    
    def __init__(self, sample_file: Path, output_file: Path = None):
        self.sample_file = sample_file
        self.pp = pprint.PrettyPrinter(indent=2, width=100)
        self.output_file = output_file or Path("data/debug/step_outputs.txt")
        self.output_file.parent.mkdir(parents=True, exist_ok=True)
        
        # 清空输出文件
        with open(self.output_file, 'w', encoding='utf-8') as f:
            f.write(f"Step-by-Step Output Inspection\n")
            f.write(f"File: {self.sample_file}\n")
            f.write(f"Time: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write("=" * 80 + "\n\n")
        
    def write_to_file(self, content: str):
        """写入到输出文件"""
        with open(self.output_file, 'a', encoding='utf-8') as f:
            f.write(content + "\n")
    
    def log_and_print(self, content: str):
        """同时输出到终端和文件"""
        print(content)
        self.write_to_file(content)
    
    def print_header(self, step_num: int, title: str):
        """打印步骤标题"""
        header = f"\n{'='*80}\nStep {step_num}: {title}\n{'='*80}"
        self.log_and_print(header)
    
    def print_data(self, label: str, data: Any, max_items: int = None):
        """打印数据结构"""
        self.log_and_print(f"\n{label}:")
        self.log_and_print("-" * 60)
        
        if isinstance(data, list):
            info = f"Type: List, Length: {len(data)}"
            self.log_and_print(info)
            if data:
                # 如果没有指定 max_items，显示所有项目
                if max_items is None:
                    self.log_and_print(f"Showing all {len(data)} items:")
                    items_to_show = data
                else:
                    self.log_and_print(f"Showing first {min(len(data), max_items)} items:")
                    items_to_show = data[:max_items]
                
                for i, item in enumerate(items_to_show):
                    self.log_and_print(f"\n[{i}] {type(item).__name__}:")
                    if hasattr(item, 'to_dict'):
                        formatted = self.pp.pformat(item.to_dict())
                        self.write_to_file(formatted)
                        print(formatted)
                    elif isinstance(item, dict):
                        formatted = self.pp.pformat(item)
                        self.write_to_file(formatted)
                        print(formatted)
                    else:
                        content = f"  {item}"
                        self.log_and_print(content)
                
                if max_items is not None and len(data) > max_items:
                    self.log_and_print(f"\n... {len(data) - max_items} more items")
        
        elif isinstance(data, dict):
            info = f"Type: Dict, Keys: {len(data)}"
            self.log_and_print(info)
            if data:
                self.log_and_print("Content:")
                formatted = self.pp.pformat(data)
                self.write_to_file(formatted)
                print(formatted)
        
        elif hasattr(data, 'to_dict'):
            info = f"Type: {type(data).__name__}"
            self.log_and_print(info)
            self.log_and_print("Content:")
            formatted = self.pp.pformat(data.to_dict())
            self.write_to_file(formatted)
            print(formatted)
        
        else:
            info = f"Type: {type(data).__name__}"
            content = f"Content: {data}"
            self.log_and_print(info)
            self.log_and_print(content)

    def step1_inspect_preprocess(self) -> ParsedDocument:
        """第1步: 查看 PDF 解析输出"""
        self.print_header(1, "PDF Parsing Output (Preprocess)")
        
        parser = LayoutPDFParser()
        parsed_document = parser.parse_document(str(self.sample_file))
        
        self.log_and_print(f"Processing file: {self.sample_file.name}")
        
        # 显示 ParsedDocument 的基本信息
        self.print_data("ParsedDocument Basic Info", {
            "success": parsed_document.success,
            "document_blocks_count": len(parsed_document.document_blocks),
            "document_info": parsed_document.document_info,
            "processing_stats": parsed_document.processing_stats,
            "warnings": parsed_document.warnings
        })
        
        # 显示所有 DocumentBlock
        self.print_data("DocumentBlock 列表", parsed_document.document_blocks)
        
        # 显示一个包含坐标信息的块
        blocks_with_coords = [
            b for b in parsed_document.document_blocks 
            if b.metadata and b.metadata.get('char_spans')
        ]
        
        if blocks_with_coords:
            sample_block = blocks_with_coords[0]
            self.log_and_print(f"\nCoordinate Info Example (block_id: {sample_block.block_id}):")
            print("-" * 60)
            
            char_spans = sample_block.metadata.get('char_spans', [])
            spans = sample_block.metadata.get('spans', [])
            
            print(f"char_spans 数量: {len(char_spans)}")
            if char_spans:
                print("前3个字符坐标:")
                for i, char_span in enumerate(char_spans[:3]):
                    print(f"  [{i}] {char_span}")
            
            print(f"\nspans 数量: {len(spans)}")
            if spans:
                print("前2个span:")
                for i, span in enumerate(spans[:2]):
                    print(f"  [{i}] {span}")
        
        return parsed_document

    def step2_inspect_data_conversion(self, parsed_document: ParsedDocument) -> List[Dict[str, Any]]:
        """第2步: 查看数据转换输出"""
        self.print_header(2, "Data Conversion Output (ParsedDocument -> content_list)")
        
        # 模拟 masking_service._apply_masking() 的转换逻辑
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
        
        self.log_and_print(f"Conversion Result: {len(parsed_document.document_blocks)} DocumentBlock -> {len(content_list)} content_item")
        
        # 显示转换后的数据
        self.print_data("content_list", content_list)
        
        # 对比原始和转换后的数据
        if content_list:
            self.log_and_print(f"\nData Comparison Example:")
            print("-" * 60)
            
            original_block = parsed_document.document_blocks[0]
            converted_item = content_list[0]
            
            print("原始 DocumentBlock:")
            print(f"  block_id: {original_block.block_id}")
            print(f"  content: {original_block.content[:50]}...")
            print(f"  metadata keys: {list(original_block.metadata.keys()) if original_block.metadata else 'None'}")
            
            print("\n转换后 content_item:")
            print(f"  block_id: {converted_item.get('block_id')}")
            print(f"  content: {converted_item.get('content', '')[:50]}...")
            print(f"  metadata keys: {list(converted_item.get('metadata', {}).keys())}")
        
        return content_list

    def step3_inspect_entity_extraction(self, parsed_document: Any) -> Dict[str, Any]:
        """第3步: 查看实体识别输出 - 使用 MaskingService"""
        self.print_header(3, "Entity Extraction Output (via MaskingService)")
        
        # 导入 MaskingService 相关类
        from src.services.masking_service import MaskingService
        from src.core.file_manager import FileManager
        from src.doc_postprocess.core.output_manager import OutputManager
        from src.data_masking.maskers.document_masker import DocumentMasker
        from src.doc_preprocess.core.router import ProcessingRouter
        from pathlib import Path
        
        # 创建 MaskingService 实例
        file_manager = FileManager(ttl_minutes=10)
        output_manager = OutputManager("data/outputs", "uploads")
        document_masker = DocumentMasker()
        processing_router = ProcessingRouter()
        
        masking_service = MaskingService(
            file_manager=file_manager,
            document_masker=document_masker,
            processing_router=processing_router,
            output_manager=output_manager,
            upload_dir=Path("uploads"),
            output_dir=Path("data/outputs")
        )
        
        self.log_and_print("Starting entity extraction via MaskingService...")
        
        # 使用 MaskingService 进行脱敏处理
        try:
            # 读取原始文件
            import asyncio
            
            self.log_and_print(f"Reading file: {self.sample_file}")
            with open(self.sample_file, 'rb') as f:
                file_bytes = f.read()
            self.log_and_print(f"File size: {len(file_bytes)} bytes")
            
            async def run_masking():
                self.log_and_print("Calling MaskingService.process_document...")
                result = await masking_service.process_document(
                    file_name=self.sample_file.name,
                    file_bytes=file_bytes,
                    masking_options={}  # 使用默认选项
                )
                self.log_and_print("MaskingService.process_document completed")
                return result
            
            # 运行异步方法
            self.log_and_print("Starting asyncio.run...")
            masking_service_result = asyncio.run(run_masking())
            self.log_and_print("asyncio.run completed")
            
            self.log_and_print("MaskingService Results:")
            self.log_and_print(f"File ID: {masking_service_result.file_id}")
            self.log_and_print(f"Output Path: {masking_service_result.output_path}")
            self.log_and_print(f"Total Masked Blocks: {len(masking_service_result.masking_result.masked_blocks)}")
            self.log_and_print(f"Total Masking Records: {len(masking_service_result.masking_result.masking_records)}")
            
            # 统计实体类型
            entities_by_type = {}
            entities_by_source = {}
            
            for record in masking_service_result.masking_result.masking_records:
                entity_type = record.entity_type
                # 假设 source 信息在 metadata 中
                entity_source = getattr(record, 'source', 'unknown')
                entities_by_type[entity_type] = entities_by_type.get(entity_type, 0) + 1
                entities_by_source[entity_source] = entities_by_source.get(entity_source, 0) + 1
            
            self.log_and_print(f"Entities by type: {entities_by_type}")
            self.log_and_print(f"Entities by source: {entities_by_source}")
            
            # 显示脱敏结果详情
            self.print_data("MaskedBlocks", masking_service_result.masking_result.masked_blocks)
            self.print_data("MaskingRecords", masking_service_result.masking_result.masking_records)
            
            return {
                'success': True,
                'masking_result': masking_service_result.masking_result,
                'total_entities': len(masking_service_result.masking_result.masking_records),
                'entities_by_type': entities_by_type,
                'entities_by_source': entities_by_source
            }
            
        except Exception as e:
            error_message = f"MaskingService failed: {str(e)}"
            self.log_and_print(f"Error: {error_message}")
            return {
                'success': False,
                'message': error_message,
                'masking_result': None,
                'total_entities': 0
            }

    def step4_inspect_document_masking(self, content_list: List[Dict[str, Any]]) -> Dict[str, Any]:
        """第4步: 查看文档脱敏输出 (新的两阶段检测)"""
        self.print_header(4, "Document Masking Output (Two-Stage Entity Detection)")
        
        # 设置DEBUG日志级别以显示详细的6步日志
        import logging
        
        # 保存原始日志级别
        root_logger = logging.getLogger()
        masker_logger = logging.getLogger('src.data_masking.maskers.document_masker')
        old_root_level = root_logger.level
        old_masker_level = masker_logger.level
        
        # 设置DEBUG级别
        root_logger.setLevel(logging.DEBUG)
        masker_logger.setLevel(logging.DEBUG)
        
        # 确保有console handler
        if not root_logger.handlers:
            console_handler = logging.StreamHandler()
            console_handler.setLevel(logging.DEBUG)
            formatter = logging.Formatter('%(asctime)s [%(levelname)s] %(name)s: %(message)s')
            console_handler.setFormatter(formatter)
            root_logger.addHandler(console_handler)
        
        try:
            document_masker = DocumentMasker()
            
            # 准备输入数据（新格式）
            items_to_process = []
            for item in content_list:
                processed_item = {
                    'content': item.get('content', ''),
                    'block_id': item.get('block_id', 'unknown'),
                    'processing_type': item.get('processing_type', 'text'),
                    'postprocess_data': {}  # 简化的postprocess_data
                }
                items_to_process.append(processed_item)
            
            self.log_and_print(f"开始两阶段实体检测 (Regex -> LLM)...")
            self.log_and_print(f"处理 {len(items_to_process)} 个内容块")
            
            # 调用新的mask_document方法
            mask_result = document_masker.mask_document(items_to_process)
            
            self.log_and_print(f"实体检测完成!")
            print(f"  成功: {mask_result.get('success')}")
            print(f"  消息: {mask_result.get('message')}")
            
            content_with_entities = mask_result.get('content_with_entities', [])
            print(f"  处理的块数: {len(content_with_entities)}")
            
            # 统计检测到的实体
            total_entities = mask_result.get('total_entities', 0)
            entities_by_type = {}
            entities_by_source = {}
            
            for item in content_with_entities:
                entities = item.get('detected_entities', [])
                
                for entity in entities:
                    # 按类型统计
                    label = entity.get('label', 'unknown')
                    entities_by_type[label] = entities_by_type.get(label, 0) + 1
                    
                    # 按来源统计
                    source = entity.get('detected_by', 'unknown')
                    entities_by_source[source] = entities_by_source.get(source, 0) + 1
            
            print(f"  总实体数: {total_entities}")
            print(f"  按类型统计: {entities_by_type}")
            print(f"  按来源统计: {entities_by_source}")
            
            # 显示检测结果详情
            self.print_data("content_with_entities", content_with_entities)
            
            return {
                'success': True,
                'content_with_entities': content_with_entities,
                'total_entities': total_entities,
                'entities_by_type': entities_by_type,
                'entities_by_source': entities_by_source
            }
            
        finally:
            # 恢复原来的日志级别
            root_logger.setLevel(old_root_level)
            masker_logger.setLevel(old_masker_level)

    def step5_inspect_data_rebuild(self, parsed_document: ParsedDocument, mask_result: Dict[str, Any]) -> List[MaskedBlock]:
        """第5步: 查看数据重建输出"""
        self.print_header(5, "Data Rebuild Output (mask_result -> MaskedBlock)")
        
        original_blocks = parsed_document.document_blocks
        masked_content_list = mask_result.get("masked_content_list", [])
        masking_info = mask_result.get("masking_info", {})
        
        # 构建块实体映射
        block_entities = {}
        for entity_id, entity_info in masking_info.items():
            block_id = entity_info.get("block_id")
            block_entities.setdefault(block_id, []).append(entity_id)
        
        self.log_and_print(f"Data Rebuild Info:")
        print(f"  原始块数: {len(original_blocks)}")
        print(f"  脱敏内容数: {len(masked_content_list)}")
        print(f"  实体映射: {len(block_entities)} 个块有实体")
        
        # 显示块实体映射
        self.print_data("block_entities 映射", block_entities)
        
        # 重建 MaskedBlock
        masked_blocks = []
        
        self.log_and_print(f"\nStarting MaskedBlock Rebuild:")
        print("-" * 60)
        
        for index, masked_content in enumerate(masked_content_list):
            if index < len(original_blocks):
                original_block = original_blocks[index]
                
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
                    mask_regions=masked_content.get("mask_regions", []),
                )
                masked_blocks.append(masked_block)
                
                # 显示重建过程
                if index < 3:  # 只显示前3个
                    print(f"\n[{index}] 重建 {original_block.block_id}:")
                    print(f"  原始内容: {original_block.content[:50]}...")
                    print(f"  脱敏内容: {masked_content.get('content', '')[:50]}...")
                    print(f"  有敏感数据: {bool(entities)}")
                    print(f"  实体数量: {len(block_entities.get(original_block.block_id, []))}")
        
        # 显示重建结果
        self.print_data("MaskedBlock 列表", masked_blocks)
        
        return masked_blocks

    def step6_inspect_coordinate_mapping(self, original_blocks: List[DocumentBlock], masked_blocks: List[MaskedBlock]):
        """第6步: 查看坐标映射输出"""
        self.print_header(6, "Coordinate Mapping Output (apply_mask_regions)")
        
        self.log_and_print(f"Pre-mapping Status:")
        print(f"  原始块数: {len(original_blocks)}")
        print(f"  脱敏块数: {len(masked_blocks)}")
        
        # 检查映射前的遮挡区域
        regions_before = sum(len(b.mask_regions) for b in masked_blocks)
        print(f"  映射前遮挡区域: {regions_before}")
        
        # 执行坐标映射
        self.log_and_print(f"\nExecuting coordinate mapping...")
        apply_mask_regions(original_blocks, masked_blocks)
        
        # 检查映射后的遮挡区域
        regions_after = sum(len(b.mask_regions) for b in masked_blocks)
        print(f"  映射后遮挡区域: {regions_after}")
        
        # 显示有遮挡区域的块
        blocks_with_regions = [b for b in masked_blocks if b.mask_regions]
        
        self.log_and_print(f"\nMask Regions Details:")
        print("-" * 60)
        print(f"有遮挡区域的块: {len(blocks_with_regions)}")
        
        # 显示前几个遮挡区域
        for i, block in enumerate(blocks_with_regions[:3]):
            print(f"\n[{i}] Block: {block.block_id}")
            print(f"  遮挡区域数: {len(block.mask_regions)}")
            print(f"  原始内容: {block.original_content[:50]}...")
            print(f"  脱敏内容: {block.masked_content[:50]}...")
            
            # 显示遮挡区域详情
            for j, region in enumerate(block.mask_regions[:2]):  # 只显示前2个区域
                print(f"\n  区域[{j}]:")
                print(f"    类型: {region.get('type')}")
                print(f"    页面: {region.get('page')}")
                print(f"    坐标框数: {len(region.get('bboxes', []))}")
                if region.get('bboxes'):
                    print(f"    首个坐标: {region['bboxes'][0]}")
                print(f"    原始文本: '{region.get('original', '')}'")
                print(f"    替换文本: '{region.get('replacement', '')}'")
        
        # 显示完整的遮挡区域数据结构
        if blocks_with_regions:
            sample_block = blocks_with_regions[0]
            self.print_data(f"示例遮挡区域 ({sample_block.block_id})", sample_block.mask_regions)

    def run_inspection(self):
        """运行完整的输出检查"""
        self.log_and_print(f"Starting step-by-step output inspection: {self.sample_file.name}")
        
        # 第1步: PDF解析
        parsed_document = self.step1_inspect_preprocess()
        
        # 第2步: 数据转换
        content_list = self.step2_inspect_data_conversion(parsed_document)
        
        # 第3步: 完整脱敏流程 (使用 MaskingService)
        masking_result = self.step3_inspect_entity_extraction(parsed_document)
        
        # 显示最终结果
        self.print_header(4, "Final Masking Results Summary")
        if masking_result.get('success', False):
            self.log_and_print("✅ 脱敏流程完成")
            self.log_and_print(f"总共检测到 {masking_result.get('total_entities', 0)} 个实体")
            
            # 显示最终的脱敏结果统计
            result = masking_result.get('masking_result')
            if result:
                self.log_and_print(f"脱敏块数: {len(result.masked_blocks)}")
                self.log_and_print(f"脱敏记录数: {len(result.masking_records)}")
                
                # 显示处理统计
                if hasattr(result, 'processing_stats'):
                    self.log_and_print(f"处理统计: {result.processing_stats}")
        else:
            self.log_and_print("❌ 脱敏流程失败")
            self.log_and_print(f"错误信息: {masking_result.get('message', '未知错误')}")
        
        self.log_and_print("\n说明: 在新架构中，MaskingService 已经完成了完整的脱敏流程")
        self.log_and_print("包括: 实体检测 -> 脱敏处理 -> 坐标映射 -> 格式保持")
        
        self.log_and_print(f"\nOutput inspection completed!")


def main():
    """主函数"""
    import argparse
    
    parser = argparse.ArgumentParser(description="检查文档脱敏流程每一步的输出")
    parser.add_argument("pdf_file", nargs="?", help="要处理的PDF文件路径")
    parser.add_argument("--list-samples", action="store_true", help="列出可用的示例文件")
    parser.add_argument("--output", "-o", help="输出文件路径 (默认: data/debug/step_outputs.txt)")
    parser.add_argument("--quiet", "-q", action="store_true", help="只输出到文件，不显示在终端")
    
    args = parser.parse_args()
    
    # 如果要求列出示例文件
    if args.list_samples:
        print("📁 可用的示例文件:")
        samples_dir = Path("data/samples")
        if samples_dir.exists():
            for pdf_file in samples_dir.glob("*.pdf"):
                print(f"  - {pdf_file}")
        else:
            print("  没有找到 data/samples 目录")
        return
    
    # 确定要处理的文件
    if args.pdf_file:
        sample_file = Path(args.pdf_file)
        if not sample_file.exists():
            print(f"❌ 文件不存在: {sample_file}")
            return
    else:
        # 自动查找示例文件
        sample_files = [
            Path("data/samples/debug_page_1.pdf"),
            Path("data/samples/【202506-TR-009】【NS25623】Purchase_Agreement-Nest_Inew_Limited_20241121 (1).pdf"),
        ]
        
        sample_file = None
        for file_path in sample_files:
            if file_path.exists():
                sample_file = file_path
                break
        
        if not sample_file:
            print("❌ 找不到示例PDF文件")
            print("\n使用方法:")
            print("  python dev_scripts/inspect_step_outputs.py <PDF文件路径>")
            print("  python dev_scripts/inspect_step_outputs.py --list-samples")
            print("\n或确保以下文件之一存在:")
            for f in sample_files:
                print(f"  - {f}")
            return
    
    # 确定输出文件
    output_file = Path(args.output) if args.output else None
    
    # 运行输出检查
    inspector = OutputInspector(sample_file, output_file)
    
    if args.quiet:
        # 重定向print函数，只输出到文件
        import io
        import sys
        old_stdout = sys.stdout
        sys.stdout = io.StringIO()
        
        try:
            inspector.run_inspection()
        finally:
            sys.stdout = old_stdout
        
        print(f"Output saved to: {inspector.output_file}")
    else:
        inspector.run_inspection()
        print(f"\nDetailed output saved to: {inspector.output_file}")


if __name__ == "__main__":
    main()
