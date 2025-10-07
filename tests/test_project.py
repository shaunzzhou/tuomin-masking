#!/usr/bin/env python3
"""
项目测试脚本
用于验证各个模块是否正常工作
"""

import sys
import os
from pathlib import Path

# 添加项目根目录到Python路径
sys.path.insert(0, str(Path(__file__).parent.parent))


def test_imports():
    """测试模块导入"""
    print("测试模块导入...")
    
    try:
        from src.doc_preprocess.pdf2md import process_pdf_file
        print("✓PDF转换模块导入成功")
    except Exception as e:
        print(f"✗PDF转换模块导入失败: {e}")
        return False
    
    try:
        from src.data_masking.entity_extractors import CombinedEntityExtractor
        print("✓NER模型模块导入成功")
    except Exception as e:
        print(f"✗NER模型模块导入失败: {e}")
        return False
    
    try:
        from src.data_masking.maskers.data_masker import DataMasker
        print("✓数据脱敏器模块导入成功")
    except Exception as e:
        print(f"✗数据脱敏器模块导入失败: {e}")
        return False
    
    try:
        from src.data_masking.maskers.document_masker import DocumentMasker
        print("✓文档脱敏器模块导入成功")
    except Exception as e:
        print(f"✗文档脱敏器模块导入失败: {e}")
        return False
    
    return True


def test_ner_model():
    """测试NER模型"""
    print("\n测试NER模型...")
    
    try:
        from src.data_masking.entity_extractors import CombinedEntityExtractor
        
        # 创建提取器（不加载模型，只测试类创建）
        extractor = CombinedEntityExtractor()
        print("✓NER模型创建成功")
        
        # 测试文本
        test_text = "张三在北京大学工作, 电话是13812345678, 邮箱是zhangsan@example.com"
        
        # 提取实体
        entities = extractor.extract_entities(test_text)
        print(f"✓实体提取成功，识别出{len(entities)}个实体")
        
        for entity in entities:
            print(f"- {entity['text']} -> {entity['label']}")
        
        return True
        
    except Exception as e:
        print(f"✗NER模型测试失败: {e}")
        return False


def test_data_masker():
    """测试数据脱敏器"""
    print("\n测试数据脱敏器...")
    
    try:
        from src.data_masking.maskers.data_masker import DataMasker
        
        # 创建脱敏器
        masker = DataMasker("test_masking_map.pkl")
        print("✓数据脱敏器创建成功")
        
        # 测试文本
        test_text = "张三在北京大学工作, 电话是13812345678, 邮箱是zhangsan@example.com"
        
        # 脱敏处理
        masked_text, masking_info = masker.mask_text(test_text)
        print(f"✓文本脱敏成功，处理了{len(masking_info)}个实体")
        
        print(f"原始文本: {test_text}")
        print(f"脱敏文本: {masked_text}")
        
        # 恢复文本
        unmasked_text = masker.unmask_text(masked_text)
        print(f"恢复文本: {unmasked_text}")
        
        # 清理测试文件
        if os.path.exists("test_masking_map.pkl"):
            os.remove("test_masking_map.pkl")
        
        return True
        
    except Exception as e:
        print(f"✗数据脱敏器测试失败: {e}")
        return False


def test_document_masker():
    """测试文档脱敏器"""
    print("\n测试文档脱敏器...")
    
    try:
        from src.data_masking.maskers.document_masker import DocumentMasker
        
        # 创建文档脱敏器
        masker = DocumentMasker("test_masking_map.pkl")
        print("✓文档脱敏器创建成功")
        
        # 测试内容列表
        content_list = [
            {
                "type": "title",
                "content": "张三的个人信息",
                "level": 1,
                "page": 1
            },
            {
                "type": "text",
                "content": "姓名: 张三, 电话: 13812345678, 邮箱: zhangsan@example.com",
                "page": 1
            }
        ]
        
        # 脱敏处理
        result = masker.mask_document(content_list)
        
        if result['success']:
            print(f"✓文档脱敏成功，处理了{result['total_entities']}个实体")
            
            # 生成脱敏后的Markdown
            masked_markdown = masker.generate_masked_markdown(result['masked_content_list'])
            print(f"✓脱敏Markdown生成成功, 长度: {len(masked_markdown)}")
            
        else:
            print(f"✗文档脱敏失败: {result['message']}")
            return False
        
        # 清理测试文件
        if os.path.exists("test_masking_map.pkl"):
            os.remove("test_masking_map.pkl")
        
        return True
        
    except Exception as e:
        print(f"✗文档脱敏器测试失败: {e}")
        return False


def main():
    """主测试函数"""
    print("文档脱敏工具-项目测试")
    print("=" * 50)
    
    tests = [
        test_imports,
        test_ner_model,
        test_data_masker,
        test_document_masker
    ]
    
    passed = 0
    total = len(tests)
    
    for test in tests:
        if test():
            passed += 1
        print()
    
    print("测试结果")
    print("=" * 20)
    print(f"通过: {passed}/{total}")
    
    if passed == total:
        print("✓所有测试通过！项目配置正确。")
        return 0
    else:
        print("✗部分测试失败，请检查配置。")
        return 1


if __name__ == "__main__":
    sys.exit(main())
