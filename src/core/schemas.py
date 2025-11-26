"""
统一数据格式Schema定义
定义ParsedDocument和MaskingResult等标准化数据结构
"""

from typing import Dict, Any, List, Optional
from dataclasses import dataclass
from datetime import datetime


# 文档块格式-支持文本类和图像类处理
@dataclass
class DocumentBlock:
    """统一的文档块格式"""
    block_id: str  # 唯一标识
    block_type: str  # "heading", "paragraph", "table", "image", "list"
    processing_type: str  # "text"或"image"-决定脱敏方式

    # 文本信息（文本类必有，图像类可选）
    content: str  # 文本内容
    level: int = 0  # 层级（标题用）

    # 位置信息（图像类必有，文本类可选）
    coordinates: Optional[Dict[str, Any]] = None  # 在页面中的位置

    # 质量信息
    confidence: float = 1.0  # 解析置信度
    metadata: Optional[Dict[str, Any]] = None  # 额外信息

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式"""
        result = {
            "block_id": self.block_id,
            "block_type": self.block_type,
            "processing_type": self.processing_type,
            "content": self.content,
            "level": self.level,
            "confidence": self.confidence
        }
        if self.coordinates:
            result["coordinates"] = self.coordinates
        if self.metadata:
            result["metadata"] = self.metadata
        return result

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'DocumentBlock':
        """从字典创建实例"""
        return cls(
            block_id=data["block_id"],
            block_type=data["block_type"],
            processing_type=data["processing_type"],
            content=data["content"],
            level=data.get("level", 0),
            coordinates=data.get("coordinates"),
            confidence=data.get("confidence", 1.0),
            metadata=data.get("metadata")
        )


# 文档解析器输出格式
@dataclass
class ParsedDocument:
    """文档解析器输出的标准格式"""
    success: bool
    document_blocks: List[DocumentBlock]
    document_info: Dict[str, Any]
    processing_stats: Dict[str, Any]
    warnings: List[str] = None
    file_type: str = None

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式"""
        return {
            "success": self.success,
            "document_blocks": [block.to_dict() for block in self.document_blocks],
            "document_info": self.document_info,
            "processing_stats": self.processing_stats,
            "warnings": self.warnings or []
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ParsedDocument':
        """从字典创建实例"""
        blocks = [DocumentBlock.from_dict(block_data) for block_data in data["document_blocks"]]
        return cls(
            success=data["success"],
            document_blocks=blocks,
            document_info=data["document_info"],
            processing_stats=data["processing_stats"],
            warnings=data.get("warnings", [])
        )


# 脱敏后的文档块格式
@dataclass
class MaskedBlock:
    """脱敏后的文档块"""
    # 继承原始块的基本信息
    block_id: str
    block_type: str
    processing_type: str
    coordinates: Optional[Dict[str, Any]] = None
    confidence: float = 1.0
    metadata: Optional[Dict[str, Any]] = None

    # 脱敏结果-根据processing_type不同
    masked_content: str = ""  # 文本类：替换后文本；图像类：原始OCR文本
    mask_regions: List[Dict[str, Any]] = None  # 图像类：遮挡区域坐标；文本类：空列表

    # 脱敏状态
    has_sensitive_data: bool = False  # 是否包含敏感信息
    entities_in_block: List[str] = None  # 本块中的实体ID列表

    # 恢复信息（加密存储）
    original_content: str = ""  # 原始内容
    recovery_data: Optional[Dict[str, Any]] = None  # 恢复所需的额外数据

    def __post_init__(self):
        if self.mask_regions is None:
            self.mask_regions = []
        if self.entities_in_block is None:
            self.entities_in_block = []

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式"""
        result = {
            "block_id": self.block_id,
            "block_type": self.block_type,
            "processing_type": self.processing_type,
            "masked_content": self.masked_content,
            "mask_regions": self.mask_regions,
            "has_sensitive_data": self.has_sensitive_data,
            "entities_in_block": self.entities_in_block,
            "original_content": self.original_content,
            "confidence": self.confidence
        }
        if self.coordinates:
            result["coordinates"] = self.coordinates
        if self.metadata:
            result["metadata"] = self.metadata
        if self.recovery_data:
            result["recovery_data"] = self.recovery_data
        return result

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'MaskedBlock':
        """从字典创建实例"""
        return cls(
            block_id=data["block_id"],
            block_type=data["block_type"],
            processing_type=data["processing_type"],
            coordinates=data.get("coordinates"),
            confidence=data.get("confidence", 1.0),
            metadata=data.get("metadata"),
            masked_content=data.get("masked_content", ""),
            mask_regions=data.get("mask_regions", []),
            has_sensitive_data=data.get("has_sensitive_data", False),
            entities_in_block=data.get("entities_in_block", []),
            original_content=data.get("original_content", ""),
            recovery_data=data.get("recovery_data")
        )


# 单条脱敏记录
@dataclass
class MaskingRecord:
    """单条脱敏记录"""
    entity_id: str  # 实体唯一ID
    entity_type: str  # 实体类型
    block_id: str  # 所在文档块ID

    # 文本类脱敏信息
    original_text: str  # 原始敏感文本（加密）
    masked_text: str  # 替换后文本
    text_position: Optional[Dict[str, int]] = None  # 在文本中的位置

    # 图像类遮挡信息
    mask_region: Optional[Dict[str, float]] = None  # 遮挡区域坐标

    # 识别信息
    confidence: float = 1.0  # AI识别置信度
    masking_rule: str = "default"  # 使用的脱敏规则
    created_at: str = ""  # 创建时间

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.now().isoformat()

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式"""
        result = {
            "entity_id": self.entity_id,
            "entity_type": self.entity_type,
            "block_id": self.block_id,
            "original_text": self.original_text,
            "masked_text": self.masked_text,
            "confidence": self.confidence,
            "masking_rule": self.masking_rule,
            "created_at": self.created_at
        }
        if self.text_position:
            result["text_position"] = self.text_position
        if self.mask_region:
            result["mask_region"] = self.mask_region
        return result

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'MaskingRecord':
        """从字典创建实例"""
        return cls(
            entity_id=data["entity_id"],
            entity_type=data["entity_type"],
            block_id=data["block_id"],
            original_text=data["original_text"],
            masked_text=data["masked_text"],
            text_position=data.get("text_position"),
            mask_region=data.get("mask_region"),
            confidence=data.get("confidence", 1.0),
            masking_rule=data.get("masking_rule", "default"),
            created_at=data.get("created_at", "")
        )


# 脱敏处理器输出格式
@dataclass
class MaskingResult:
    """脱敏处理器输出的标准格式"""
    success: bool
    masked_blocks: List[MaskedBlock]
    masking_records: List[MaskingRecord]
    masking_stats: Dict[str, Any]
    document_info: Dict[str, Any]  # 来自ParsedDocument
    warnings: List[str] = None

    def __post_init__(self):
        if self.warnings is None:
            self.warnings = []

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式"""
        return {
            "success": self.success,
            "masked_blocks": [block.to_dict() for block in self.masked_blocks],
            "masking_records": [record.to_dict() for record in self.masking_records],
            "masking_stats": self.masking_stats,
            "document_info": self.document_info,
            "warnings": self.warnings
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'MaskingResult':
        """从字典创建实例"""
        blocks = [MaskedBlock.from_dict(block_data) for block_data in data["masked_blocks"]]
        records = [MaskingRecord.from_dict(record_data) for record_data in data["masking_records"]]
        return cls(
            success=data["success"],
            masked_blocks=blocks,
            masking_records=records,
            masking_stats=data["masking_stats"],
            document_info=data["document_info"],
            warnings=data.get("warnings", [])
        )


# API响应格式
@dataclass
class ApiResponse:
    """API响应的标准格式"""
    success: bool
    message: str
    data: Optional[Dict[str, Any]] = None
    warnings: List[str] = None
    request_id: str = ""

    def __post_init__(self):
        if self.warnings is None:
            self.warnings = []
        if not self.request_id:
            import uuid
            self.request_id = str(uuid.uuid4())

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式"""
        result = {
            "success": self.success,
            "message": self.message,
            "request_id": self.request_id
        }
        if self.data:
            result["data"] = self.data
        if self.warnings:
            result["warnings"] = self.warnings
        return result

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ApiResponse':
        """从字典创建实例"""
        return cls(
            success=data["success"],
            message=data["message"],
            data=data.get("data"),
            warnings=data.get("warnings", []),
            request_id=data.get("request_id", "")
        )


# 错误响应格式
@dataclass
class ErrorResponse:
    """错误响应的标准格式"""
    success: bool = False
    error: Dict[str, Any] = None
    request_id: str = ""
    timestamp: str = ""

    def __post_init__(self):
        if not self.request_id:
            import uuid
            self.request_id = str(uuid.uuid4())
        if not self.timestamp:
            self.timestamp = datetime.now().isoformat()

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式"""
        return {
            "success": self.success,
            "error": self.error,
            "request_id": self.request_id,
            "timestamp": self.timestamp
        }

    @classmethod
    def create_error(
            cls,
            code: str,
            message: str,
            details: str = "",
            component: str = "",
            suggestion: str = "",
            recoverable: bool = True
    ) -> 'ErrorResponse':
        """创建标准错误响应"""
        error_data = {
            "code": code,
            "message": message,
            "details": details,
            "component": component,
            "suggestion": suggestion,
            "recoverable": recoverable
        }
        return cls(error=error_data)


# 错误代码常量
class ErrorCodes:
    """标准错误代码"""
    INVALID_FILE_TYPE = "INVALID_FILE_TYPE"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    PROCESSING_TIMEOUT = "PROCESSING_TIMEOUT"
    MODEL_LOAD_ERROR = "MODEL_LOAD_ERROR"
    PDF_PARSE_ERROR = "PDF_PARSE_ERROR"
    DOCLING_API_ERROR = "DOCLING_API_ERROR"
    MASKING_FAILED = "MASKING_FAILED"
    OUTPUT_FAILED = "OUTPUT_FAILED"
    UNAUTHORIZED = "UNAUTHORIZED"
    MISSING_API_KEY = "MISSING_API_KEY"
    INVALID_API_KEY = "INVALID_API_KEY"
    UNEXPECTED_ERROR = "UNEXPECTED_ERROR"


# 错误消息映射
ERROR_MESSAGES = {
    ErrorCodes.INVALID_FILE_TYPE: "不支持的文件类型",
    ErrorCodes.FILE_TOO_LARGE: "文件过大",
    ErrorCodes.PROCESSING_TIMEOUT: "处理超时",
    ErrorCodes.MODEL_LOAD_ERROR: "AI模型加载失败",
    ErrorCodes.PDF_PARSE_ERROR: "PDF解析失败",
    ErrorCodes.DOCLING_API_ERROR: "Docling API调用失败",
    ErrorCodes.MASKING_FAILED: "文档脱敏失败",
    ErrorCodes.OUTPUT_FAILED: "输出生成失败",
    ErrorCodes.UNAUTHORIZED: "API Key无效",
    ErrorCodes.MISSING_API_KEY: "缺少API Key",
    ErrorCodes.INVALID_API_KEY: "无效的API Key",
    ErrorCodes.UNEXPECTED_ERROR: "未知错误"
}
