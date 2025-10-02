#!/usr/bin/env python3
"""
专门用于修复 change_tracker.py 文件的脚本
"""

import re
import os

def fix_change_tracker():
    """修复 change_tracker.py 文件中的空格和缩进问题"""
    file_path = "src/data_masking/maskers/change_tracker.py"
    
    # 确保文件存在
    if not os.path.exists(file_path):
        print(f"文件不存在: {file_path}")
        return False
    
    # 读取文件内容
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # 修复导入语句
    content = content.replace('from datetimeimport datetime', 'from datetime import datetime')
    content = content.replace('from typingimport Dict', 'from typing import Dict')
    content = content.replace('from pathlibimport Path', 'from pathlib import Path')
    
    # 修复常见的空格问题
    fixes = {
        'or iginal': 'original',
        'in fo': 'info',
        'is oformat': 'isoformat',
        'in dent': 'indent',
        'Exceptionase': 'Exception as e',
        'logger.in fo': 'logger.info',
        'encoding = ': 'encoding=',
        'ensure_ascii = ': 'ensure_ascii=',
        'changeinself': 'change in self',
        'for in foin': 'for info in',
        'foinenumerate': 'fo in enumerate',
        'countinstats': 'count in stats',
        'changeforchangein': 'change for change in',
        'return[]': 'return []',
    }
    
    for old, new in fixes.items():
        content = content.replace(old, new)
    
    # 修复with语句中的as后面没有空格的问题
    content = re.sub(r'\)as ([a-zA-Z])', r') as \1', content)
    
    # 修复缩进问题 - 为类方法添加适当的缩进
    lines = content.split('\n')
    fixed_lines = []
    
    in_class = False
    in_method = False
    class_indent = 0
    
    for line in lines:
        stripped = line.lstrip()
        
        # 跳过空行
        if not stripped:
            fixed_lines.append('')
            continue
        
        # 检测类定义
        if stripped.startswith('class '):
            in_class = True
            class_indent = len(line) - len(stripped)
            fixed_lines.append(line)
            continue
        
        # 类内的文档字符串
        if in_class and stripped.startswith('"""') and not in_method:
            fixed_lines.append(' ' * (class_indent + 4) + stripped)
            continue
        
        # 类方法定义
        if in_class and stripped.startswith('def '):
            in_method = True
            fixed_lines.append(' ' * (class_indent + 4) + stripped)
            continue
        
        # 方法内的代码
        if in_method:
            if stripped.startswith('"""'):
                fixed_lines.append(' ' * (class_indent + 8) + stripped)
            elif stripped.startswith('Args:') or stripped.startswith('Returns:'):
                fixed_lines.append(' ' * (class_indent + 8) + stripped)
            elif stripped.startswith('#'):
                fixed_lines.append(' ' * (class_indent + 8) + stripped)
            elif stripped and not stripped.startswith('def ') and not stripped.startswith('class '):
                fixed_lines.append(' ' * (class_indent + 8) + stripped)
            else:
                in_method = False
                if stripped.startswith('def '):
                    fixed_lines.append(' ' * (class_indent + 4) + stripped)
                    in_method = True
                else:
                    fixed_lines.append(line)
        else:
            fixed_lines.append(line)
    
    fixed_content = '\n'.join(fixed_lines)
    
    # 保存修复后的文件
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(fixed_content)
    
    print(f"已修复文件: {file_path}")
    return True

if __name__ == "__main__":
    fix_change_tracker()
