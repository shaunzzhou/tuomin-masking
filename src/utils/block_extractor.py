"""
Block extraction utility for saving parser output information
"""

import json
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional
from datetime import datetime

from src.core.schemas import ParsedDocument, DocumentBlock

logger = logging.getLogger(__name__)


def extract_blocks_info(parsed_document: ParsedDocument, include_coordinates: bool = False) -> Dict[str, Any]:
    """
    Extract block information from parsed document in a readable format
    
    Args:
        parsed_document: The parsed document containing blocks
        include_coordinates: Whether to include coordinate information
        
    Returns:
        Dictionary with organized block information
    """
    if not parsed_document.success or not parsed_document.document_blocks:
        return {
            "success": False,
            "message": "No blocks found in parsed document",
            "blocks": []
        }
    
    # Group blocks by page
    pages_info = {}
    total_blocks = len(parsed_document.document_blocks)
    
    for block in parsed_document.document_blocks:
        # Extract page number from block_id (e.g., "page1_block8" -> "page1")
        page_id = "unknown"
        if block.block_id and "_" in block.block_id:
            parts = block.block_id.split("_")
            if parts[0].startswith("page"):
                page_id = parts[0]
        
        if page_id not in pages_info:
            pages_info[page_id] = {
                "page_id": page_id,
                "blocks": []
            }
        
        # Extract block info
        block_info = {
            "block_id": block.block_id,
            "block_type": block.block_type,
            "processing_type": block.processing_type,
            "content": block.content,
            "content_length": len(block.content) if block.content else 0,
            "level": block.level,
            "confidence": block.confidence
        }
        
        # Add coordinates if requested and available
        if include_coordinates and block.coordinates:
            block_info["coordinates"] = block.coordinates
            
        # Add metadata if available
        if block.metadata:
            block_info["metadata"] = block.metadata
            
        pages_info[page_id]["blocks"].append(block_info)
    
    # Sort pages by page number
    sorted_pages = []
    for page_id in sorted(pages_info.keys()):
        page_data = pages_info[page_id]
        page_data["block_count"] = len(page_data["blocks"])
        sorted_pages.append(page_data)
    
    return {
        "success": True,
        "extraction_time": datetime.now().isoformat(),
        "document_info": parsed_document.document_info,
        "processing_stats": parsed_document.processing_stats,
        "total_blocks": total_blocks,
        "total_pages": len(pages_info),
        "pages": sorted_pages
    }


def save_blocks_to_file(
    parsed_document: ParsedDocument, 
    output_path: Path, 
    file_id: str,
    include_coordinates: bool = False,
    format_type: str = "json",
    max_content_length: Optional[int] = None
) -> Optional[Path]:
    """
    Save block information to a file
    
    Args:
        parsed_document: The parsed document containing blocks
        output_path: Directory to save the file
        file_id: Unique identifier for the file
        include_coordinates: Whether to include coordinate information
        format_type: Output format ("json" or "txt")
        max_content_length: Maximum content length to display (None = no limit)
        
    Returns:
        Path to the saved file or None if failed
    """
    try:
        # Extract block information
        blocks_info = extract_blocks_info(parsed_document, include_coordinates)
        
        if not blocks_info["success"]:
            logger.warning(f"No blocks to extract for file_id: {file_id}")
            return None
        
        # Create output directory if it doesn't exist
        output_path.mkdir(parents=True, exist_ok=True)
        
        # Generate filename
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"parser_blocks_{file_id}_{timestamp}.{format_type}"
        file_path = output_path / filename
        
        if format_type == "json":
            # Save as JSON
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(blocks_info, f, indent=2, ensure_ascii=False)
        
        elif format_type == "txt":
            # Save as readable text
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(f"Parser Blocks Information\n")
                f.write(f"========================\n")
                f.write(f"File ID: {file_id}\n")
                f.write(f"Extraction Time: {blocks_info['extraction_time']}\n")
                f.write(f"Total Blocks: {blocks_info['total_blocks']}\n")
                f.write(f"Total Pages: {blocks_info['total_pages']}\n\n")
                
                # Write document info
                if blocks_info.get("document_info"):
                    f.write("Document Info:\n")
                    for key, value in blocks_info["document_info"].items():
                        f.write(f"  {key}: {value}\n")
                    f.write("\n")
                
                # Write page blocks
                for page in blocks_info["pages"]:
                    f.write(f"=== {page['page_id'].upper()} ({page['block_count']} blocks) ===\n")
                    
                    for i, block in enumerate(page["blocks"], 1):
                        f.write(f"\n{i}. Block ID: {block['block_id']}\n")
                        f.write(f"   Type: {block['block_type']} | Processing: {block['processing_type']}\n")
                        f.write(f"   Confidence: {block['confidence']:.3f} | Length: {block['content_length']} chars\n")
                        
                        # Show content preview
                        content = block['content']
                        if max_content_length is not None and len(content) > max_content_length:
                            content_preview = content[:max_content_length] + "..."
                        else:
                            content_preview = content
                        f.write(f"   Content: {content_preview}\n")
                        
                        # Show coordinates if included
                        if include_coordinates and block.get('coordinates'):
                            f.write(f"   Coordinates: {block['coordinates']}\n")
                        
                        f.write("   " + "-" * 50 + "\n")
                    
                    f.write("\n")
        
        else:
            logger.error(f"Unsupported format type: {format_type}")
            return None
        
        logger.info(f"Blocks information saved to: {file_path}")
        return file_path
        
    except Exception as e:
        logger.error(f"Failed to save blocks information: {e}")
        return None


def get_block_summary(parsed_document: ParsedDocument) -> Dict[str, Any]:
    """
    Get a quick summary of blocks without saving to file
    
    Args:
        parsed_document: The parsed document containing blocks
        
    Returns:
        Summary information about the blocks
    """
    if not parsed_document.success or not parsed_document.document_blocks:
        return {"total_blocks": 0, "pages": {}}
    
    pages_summary = {}
    block_types = {}
    processing_types = {}
    
    for block in parsed_document.document_blocks:
        # Count by page
        page_id = "unknown"
        if block.block_id and "_" in block.block_id:
            parts = block.block_id.split("_")
            if parts[0].startswith("page"):
                page_id = parts[0]
        
        pages_summary[page_id] = pages_summary.get(page_id, 0) + 1
        
        # Count by block type
        block_types[block.block_type] = block_types.get(block.block_type, 0) + 1
        
        # Count by processing type
        processing_types[block.processing_type] = processing_types.get(block.processing_type, 0) + 1
    
    return {
        "total_blocks": len(parsed_document.document_blocks),
        "pages": pages_summary,
        "block_types": block_types,
        "processing_types": processing_types
    }
