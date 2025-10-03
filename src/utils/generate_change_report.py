#!/usr/bin/env python3
"""
脱敏信息更改文件生成器
生成详细的脱敏信息更改报告
"""

import sys
import os
from datetime import datetime
from pathlib import Path

# 添加项目根目录到Python路径
sys.path.insert(0, str(Path(__file__).parent))

from src.data_masking.maskers.change_tracker import MaskingChangeTracker


def generate_comprehensive_change_report(change_id: str = None, output_dir: str = "outputs"):
    """
    生成综合脱敏信息更改报告

    Args:
        change_id: 更改ID，如果为None则生成最新更改的报告
        output_dir: 输出目录
    """
    print("生成脱敏信息更改报告...")

    # 创建更改跟踪器
    tracker = MaskingChangeTracker()

    # 获取更改历史
    changes = tracker.get_change_history()

    if not changes:
        print("没有找到任何更改记录")
        return False

    # 如果没有指定change_id，使用最新的更改
    if not change_id:
        change_id = changes[-1]['change_id']
        print(f"使用最新更改ID:{change_id}")

    # 查找指定的更改记录
    target_change = None
    for change in changes:
        if change['change_id'] == change_id:
            target_change = change
            break

    if not target_change:
        print(f"未找到更改记录:{change_id}")
        return False

    # 确保输出目录存在
    os.makedirs(output_dir, exist_ok=True)

    # 生成详细报告
    report_file = os.path.join(output_dir, f"comprehensive_change_report_{change_id}.txt")

    try:
        with open(report_file, 'w', encoding='utf-8') as f:
            f.write("脱敏信息综合更改报告\n")
            f.write("=" * 60 + "\n\n")

            # 基本信息
            f.write("基本信息\n")
            f.write("-" * 30 + "\n")
            f.write(f"更改ID:{target_change['change_id']}\n")
            f.write(f"时间戳:{target_change['timestamp']}\n")
            f.write(f"文档名称:{target_change['document_name']}\n")
            f.write(f"更改类型:{target_change['change_type']}\n")
            f.write(f"报告生成时间:{datetime.now().isoformat()}\n\n")

            if target_change['change_type'] == 'masking':
                # 脱敏统计信息
                f.write("脱敏统计信息\n")
                f.write("-" * 30 + "\n")
                stats = target_change['statistics']
                f.write(f"总脱敏实体数:{stats['total_entities']}\n")
                f.write(f"实体类型分布:\n")
                for entity_type, count in stats['entity_types'].items():
                    f.write(f"  {entity_type}:{count}个\n")
                f.write(f"置信度分布:\n")
                f.write(f"  高置信度(≥0.8):{stats['confidence_distribution']['high']}个\n")
                f.write(f"  中置信度(0.5-0.8):{stats['confidence_distribution']['medium']}个\n")
                f.write(f"  低置信度(<0.5):{stats['confidence_distribution']['low']}个\n\n")

                # 详细脱敏信息
                f.write("详细脱敏信息\n")
                f.write("-" * 30 + "\n")
                masking_info = target_change['masking_info']

                # 按实体类型分组
                entity_groups = {}
                for info in masking_info:
                    entity_type = info['entity_type']
                    if entity_type not in entity_groups:
                        entity_groups[entity_type] = []
                    entity_groups[entity_type].append(info)

                for entity_type, entities in entity_groups.items():
                    f.write(f"\n{entity_type}类型实体({len(entities)}个):\n")
                    f.write("-" * 40 + "\n")
                    for i, entity in enumerate(entities, 1):
                        f.write(f"  {i:2d}. 原始:{entity['original_text']}\n")
                        f.write(f"      脱敏:{entity['masking_token']}\n")
                        f.write(f"      位置:{entity['position'][0]}-{entity['position'][1]}\n")
                        f.write(f"      置信度:{entity.get('confidence', 1.0):.2f}\n\n")

                # 内容对比
                f.write("内容对比\n")
                f.write("-" * 30 + "\n")
                f.write("原始内容:\n")
                f.write("-" * 20 + "\n")
                original_lines = target_change['original_content'].split('\n')
                for i, line in enumerate(original_lines[:20], 1):  # 显示前20行
                    f.write(f"{i:2d}: {line}\n")
                if len(original_lines) > 20:
                    f.write(f"...(还有{len(original_lines) - 20}行)\n")

                f.write("\n脱敏内容:\n")
                f.write("-" * 20 + "\n")
                masked_lines = target_change['masked_content'].split('\n')
                for i, line in enumerate(masked_lines[:20], 1):  # 显示前20行
                    f.write(f"{i:2d}: {line}\n")
                if len(masked_lines) > 20:
                    f.write(f"...(还有{len(masked_lines) - 20}行)\n")

            # 脱敏规则说明
            f.write("\n脱敏规则说明\n")
            f.write("-" * 30 + "\n")
            f.write("本系统支持以下类型的敏感信息脱敏:\n")
            f.write("1. 基础敏感信息:\n")
            f.write("  - 手机号: 1[3-9]\\d{9}\n")
            f.write("  - 座机号: 0\\d{2,3}-?\\d{7,8}\n")
            f.write("  - 身份证号: \\d{17}[\\dXx]\n")
            f.write("  - 银行卡号: \\d{16,19}\n")
            f.write("  - 邮箱: [a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\\.[a-zA-Z]{2,}\n")
            f.write("  - IPv4地址: \\b(?:[0-9]{1,3}\\.){3}[0-9]{1,3}\\b\n")
            f.write("  - 日期: \\d{4}[-/年]\\d{1,2}[-/月]\\d{1,2}[日]?\n")
            f.write("  - 时间: \\d{1,2}:\\d{2}(:\\d{2})?\n")
            f.write("  - 金额: [¥$]\\d+(?:,\\d{3})*(?:\\.\\d{2})?\n")
            f.write("2. 扩展敏感信息:\n")
            f.write("  - 姓名、地址、公司名称\n")
            f.write("  - 工号、患者ID、病历号\n")
            f.write("  - 合同编号、交易单号\n")
            f.write("  - 统一社会信用代码\n")
            f.write("  - 诊断结果、过敏史\n")
            f.write("  - 职位、薪资、紧急联系人\n")
            f.write("  - 主治医生、法人等\n\n")

            f.write("脱敏方法:\n")
            f.write("  - 使用唯一标识符替换敏感信息\n")
            f.write("  - 保持原始格式和结构\n")
            f.write("  - 支持可逆脱敏（可恢复原始信息）\n")
            f.write("  - 记录完整的脱敏历史\n\n")

            f.write("安全说明:\n")
            f.write("  - 脱敏映射表应妥善保管\n")
            f.write("  - 定期备份脱敏历史记录\n")
            f.write("  - 遵循数据安全规范\n")
            f.write("  - 定期审查脱敏效果\n")

        print(f"综合更改报告已生成:{report_file}")
        return True

    except Exception as e:
        print(f"生成报告失败:{str(e)}")
        return False



def list_available_changes():
    """列出可用的更改记录"""
    print("可用的更改记录:")
    print("-" * 40)

    tracker = MaskingChangeTracker()
    changes = tracker.get_change_history()

    if not changes:
        print("没有找到任何更改记录")
        return

    for i, change in enumerate(changes, 1):
        print(f"{i:2d}. {change['change_id']}")
        print(f"    时间: {change['timestamp']}")
        print(f"    文档: {change['document_name']}")
        print(f"    类型: {change['change_type']}")
        if change['change_type'] == 'masking':
            stats = change['statistics']
            print(f"    实体数: {stats['total_entities']}")
        print()



def main():
    """主函数"""
    print("脱敏信息更改文件生成器")
    print("=" * 50)

    if len(sys.argv) > 1:
        if sys.argv[1] == "list":
            list_available_changes()
            return
        elif sys.argv[1] == "generate":
            change_id = sys.argv[2] if len(sys.argv) > 2 else None
            generate_comprehensive_change_report(change_id)
            return

    # 交互式模式
    print("选择操作:")
    print("1. 列出所有更改记录")
    print("2. 生成最新更改的报告")
    print("3. 生成指定更改的报告")

    choice = input("\n请输入选择(1-3): ").strip()

    if choice == "1":
        list_available_changes()
    elif choice == "2":
        generate_comprehensive_change_report()
    elif choice == "3":
        change_id = input("请输入更改ID: ").strip()
        generate_comprehensive_change_report(change_id)
    else:
        print("无效选择")



if __name__ == "__main__":
    main()
