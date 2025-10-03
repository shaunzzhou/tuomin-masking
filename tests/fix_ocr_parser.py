#!/usr/bin/env python3
"""
专门用于修复 ocr_parser.py 文件的异步方法缩进问题
"""

import os
import re

def fix_ocr_parser():
    """修复 ocr_parser.py 文件中的缩进问题"""
    file_path = "../src/doc_preprocess/image/ocr_parser.py"
    
    # 确保文件存在
    if not os.path.exists(file_path):
        print(f"文件不存在: {file_path}")
        return False
    
    # 读取文件内容
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # 修复常见的空格问题
    content = content.replace('timeout = ', 'timeout=')
    content = content.replace('follow_redirects = ', 'follow_redirects=')
    content = content.replace('headers = ', 'headers=')
    content = content.replace('json = ', 'json=')
    content = content.replace('Content - Type', 'Content-Type')
    content = content.replace('exist_ok = ', 'exist_ok=')
    content = content.replace('ensure_ascii=False, indent=', 'ensure_ascii=False, indent=')
    
    # 修复with语句中的as后面没有空格的问题
    content = re.sub(r'\)as ([a-zA-Z])', r') as \1', content)
    
    # 修复缩进问题 - 特别是异步方法的缩进
    lines = content.split('\n')
    fixed_lines = []
    
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.lstrip()
        
        # 处理特定的异步方法缩进问题
        if stripped.startswith('async def _call_api_with_retry'):
            # 这是类方法，需要缩进
            fixed_lines.append('    ' + stripped)
            i += 1
            
            # 处理方法体，确保正确缩进
            while i < len(lines) and (not lines[i].strip() or len(lines[i]) - len(lines[i].lstrip()) > 0):
                if lines[i].strip():  # 不是空行
                    current_indent = len(lines[i]) - len(lines[i].lstrip())
                    if current_indent < 8:  # 方法体应该有8个空格的缩进
                        fixed_lines.append(' ' * 8 + lines[i].lstrip())
                    else:
                        fixed_lines.append(lines[i])
                else:
                    fixed_lines.append('')  # 保留空行
                i += 1
            
            # 如果循环结束，但还有下一行，需要处理这一行
            if i < len(lines):
                continue
        
        # 处理另一个异步方法
        elif stripped.startswith('async def check_health'):
            # 这是类方法，需要缩进
            fixed_lines.append('    ' + stripped)
            i += 1
            
            # 处理方法体，确保正确缩进
            while i < len(lines) and (not lines[i].strip() or len(lines[i]) - len(lines[i].lstrip()) > 0):
                if lines[i].strip():  # 不是空行
                    current_indent = len(lines[i]) - len(lines[i].lstrip())
                    if current_indent < 8:  # 方法体应该有8个空格的缩进
                        fixed_lines.append(' ' * 8 + lines[i].lstrip())
                    else:
                        fixed_lines.append(lines[i])
                else:
                    fixed_lines.append('')  # 保留空行
                i += 1
            
            # 如果循环结束，但还有下一行，需要处理这一行
            if i < len(lines):
                continue
        
        # 其他行保持不变
        else:
            fixed_lines.append(line)
            i += 1
    
    fixed_content = '\n'.join(fixed_lines)
    
    # 保存修复后的文件
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(fixed_content)
    
    print(f"已修复文件: {file_path}")
    return True

if __name__ == "__main__":
    fix_ocr_parser()
