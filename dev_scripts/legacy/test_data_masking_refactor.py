"""
测试重构后的data_masking模块
验证双轨处理策略和技术文档要求的一致性
"""

import json
from src.data_masking.maskers.document_masker import DocumentMasker

def test_dual_track_processing():
    """测试双轨处理策略"""
    print("🧪测试双轨处理策略...")

    # 创建DocumentMasker实例
    masker = DocumentMasker()

    # 构造测试数据，符合技术文档要求的格式
    test_content_list = [
        {
            "type": "heading",
            "content": "张三的个人信息",
            "processing_type": "text",  # 文本类处理
            "block_id": "block_1",
            "level": 1
        },
        {
            "type": "paragraph",
            "content": "姓名: 李四, 电话: 13800138000, 邮箱: lisi@example.com",
            "processing_type": "text",  # 文本类处理
            "block_id": "block_2"
        },
        {
            "type": "image",
            "content": "身份证号: 110101199001011234",  # 从OCR识别出的文本
            "processing_type": "image",  # 图像类处理
            "block_id": "block_3",
            "coordinates": {
                "page": 1,
                "x": 100.0,
                "y": 200.0,
                "width": 300.0,
                "height": 50.0
            }
        }
    ]

    # 执行脱敏处理
    result = masker.mask_document(test_content_list)

    # 验证结果
    assert result['success'] == True, "脱敏处理应该成功"
    assert 'masked_content_list' in result, "应该包含脱敏后的内容"
    assert 'masking_info' in result, "应该包含脱敏信息"
    assert isinstance(result['masking_info'], dict), "脱敏信息应该是字典格式"

    print(f"脱敏处理成功，处理了{result['total_entities']}个实体")

    # 检查文本类处理结果
    text_blocks = [item for item in result['masked_content_list']
                   if item.get('processing_type') == 'text']

    for block in text_blocks:
        assert 'has_sensitive_data' in block, "文本块应该包含敏感数据标记"
        assert 'mask_regions' in block, "文本块应该包含遮挡区域字段"
        assert block['mask_regions'] == [], "文本类不应该有遮挡区域"

    print("文本类处理验证通过")

    # 检查图像类处理结果
    image_blocks = [item for item in result['masked_content_list']
                    if item.get('processing_type') == 'image']

    for block in image_blocks:
        assert 'has_sensitive_data' in block, "图像块应该包含敏感数据标记"
        assert 'mask_regions' in block, "图像块应该包含遮挡区域字段"
        if block['has_sensitive_data']:
            assert len(block['mask_regions']) > 0, "有敏感数据的图像块应该有遮挡区域"

    print("图像类处理验证通过")

    # 检查脱敏信息格式
    for entity_id, entity_info in result['masking_info'].items():
        assert 'block_id' in entity_info, "实体信息应该包含block_id"
        assert 'processing_type' in entity_info, "实体信息应该包含processing_type"

        if entity_info['processing_type'] == 'image':
            assert 'mask_region' in entity_info, "图像类实体应该包含遮挡区域"

    print("脱敏信息格式验证通过")

    print("双轨处理策略测试全部通过！")
    return True

def test_backward_compatibility():
    """测试向后兼容性"""
    print("\n🧪测试向后兼容性...")

    masker = DocumentMasker()

    # 旧格式的测试数据（没有processing_type字段）
    old_format_content = [
        {
            "type": "title",
            "content": "王五的联系方式",
            "page": 1
        },
        {
            "type": "text",
            "content": "电话: 15800158001, 地址: 北京市朝阳区",
            "page": 1
        }
    ]

    # 应该能正常处理（默认使用文本类处理）
    result = masker.mask_document(old_format_content)

    assert result['success'] == True, "向后兼容性测试应该成功"

    # 所有块都应该默认为文本类处理
    for item in result['masked_content_list']:
        if item.get('content'):  # 忽略空内容项
            assert 'mask_regions' in item, "应该包含遮挡区域字段"
            assert item['mask_regions'] == [], "默认文本类不应该有遮挡区域"

    print("向后兼容性测试通过")
    return True

if __name__ == "__main__":
    print("开始测试重构后的data_masking模块\n")

    try:
        test_dual_track_processing()
        test_backward_compatibility()

        print("\n所有测试通过! data_masking模块重构成功")
        print("符合技术文档v2.3要求")
        print("支持双轨处理策略")
        print("保持接口向后兼容")

    except Exception as e:
        print(f"\n测试失败: {str(e)}")
        import traceback
        traceback.print_exc()