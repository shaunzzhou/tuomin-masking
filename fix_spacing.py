#!/usr/bin/env python3
"""
脚本用于修复代码中的空格问题
扫描并修复常见的空格错误，如 'or iginal', 'in fo', 'in t', 'def ault' 等
"""

import os
import re
import argparse
from pathlib import Path
from typing import List, Dict, Tuple, Set

# 定义需要修复的常见空格问题模式
COMMON_FIXES = {
    r'or iginal': 'original',
    r'or iginal_': 'original_',
    r'in fo': 'info',
    r'in t': 'int',
    r'def ault': 'default',
    r'is oformat': 'isoformat',
    r'in dent': 'indent',
    r'Content - Type': 'Content-Type',
    r'timeout = ': 'timeout=',
    r'follow_redirects = ': 'follow_redirects=',
    r'datetime import': 'datetime import',
    r'typing import': 'typing import',
    r'pathlib import': 'pathlib import',
    r'in enumerate': 'in enumerate',
    r'for change in': 'for change in',
    r'for info in': 'for info in',
    r'for entity_type, count in': 'for entity_type, count in',
    r'encoding = ': 'encoding=',
    r'ensure_ascii = ': 'ensure_ascii=',
    r'confidence,1.0': 'confidence, 1.0',
    r'entity_type,0': 'entity_type, 0',
    r'return\[': 'return [',
    r'datetimeimport': 'datetime import',
    r'typingimport': 'typing import',
    r'pathlibimport': 'pathlib import',
    r'changeinself': 'change in self',
    r'changeforchangein': 'change for change in',
    r'foinenumerate': 'fo in enumerate',
    r'countinstats': 'count in stats',
    r'foinmasking_info': 'fo in masking_info',
    r'in foin': 'info in',
    r'logger.in fo': 'logger.info',
    r'in fo\[': 'info[',
    r'in fo\.': 'info.',
    r'in fo,': 'info,',
    r'Exceptionase': 'Exception as e',
}

# 定义需要修复的缩进问题
def fix_indentation(content: str) -> str:
    """修复Python文件的缩进问题"""
    lines = content.split('\n')
    fixed_lines = []
    
    in_class = False
    in_method = False
    class_indent = 0
    method_indent = 0
    async_method = False
    
    for line in lines:
        stripped = line.lstrip()
        
        # 跳过空行
        if not stripped:
            fixed_lines.append(line)
            continue
            
        # 计算当前行的缩进级别
        current_indent = len(line) - len(stripped)
        
        # 检测类定义
        if stripped.startswith('class '):
            in_class = True
            class_indent = current_indent
            fixed_lines.append(line)
            continue
            
        # 检测方法定义 (包括异步方法)
        if in_class and (stripped.startswith('def ') or stripped.startswith('async def ')):
            in_method = True
            async_method = stripped.startswith('async def ')
            method_indent = current_indent
            # 确保方法有正确的缩进（通常是类缩进 + 4个空格）
            if current_indent != class_indent + 4:
                line = ' ' * (class_indent + 4) + stripped
            fixed_lines.append(line)
            continue
            
        # 处理类内的文档字符串
        if in_class and stripped.startswith('"""') and not in_method:
            if current_indent != class_indent + 4:
                line = ' ' * (class_indent + 4) + stripped
            fixed_lines.append(line)
            continue
            
        # 处理方法内的文档字符串和代码
        if in_method and (stripped.startswith('"""') or not stripped.startswith('def ')):
            if current_indent < method_indent + 4 and not stripped.startswith('"""') and not stripped.startswith('class ') and not stripped.startswith('def '):
                line = ' ' * (method_indent + 4) + stripped
            fixed_lines.append(line)
            continue
            
        # 其他行保持不变
        fixed_lines.append(line)
        
        # 检测方法结束
        if in_method and (stripped.startswith('def ') or stripped.startswith('async def ') or stripped.startswith('class ')):
            in_method = False
            
        # 检测类结束
        if in_class and not in_method and stripped.startswith('class '):
            in_class = False
    
    return '\n'.join(fixed_lines)

def fix_file_content(content: str) -> str:
    """修复文件内容中的常见空格问题"""
    fixed_content = content
    
    # 应用常见修复
    for pattern, replacement in COMMON_FIXES.items():
        fixed_content = re.sub(pattern, replacement, fixed_content)
    
    # 修复with语句中的as后面没有空格的问题
    fixed_content = re.sub(r'\)as ([a-zA-Z])', r') as \1', fixed_content)
    
    # 修复async方法的缩进问题
    fixed_content = re.sub(r'async\s+def\s+', r'async def ', fixed_content)
    
    # 修复缩进问题
    fixed_content = fix_indentation(fixed_content)
    
    return fixed_content

def process_file(file_path: str) -> Tuple[bool, str]:
    """处理单个文件，返回是否修改和修改后的内容"""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
            
        fixed_content = fix_file_content(content)
        
        if content != fixed_content:
            return True, fixed_content
        else:
            return False, content
    except Exception as e:
        print(f"处理文件 {file_path} 时出错: {str(e)}")
        return False, ""

def scan_directory(directory: str, extensions: List[str] = ['.py']) -> Dict[str, Tuple[bool, str]]:
    """扫描目录中的所有文件，返回需要修复的文件列表"""
    results = {}
    
    for root, _, files in os.walk(directory):
        for file in files:
            if any(file.endswith(ext) for ext in extensions):
                file_path = os.path.join(root, file)
                changed, content = process_file(file_path)
                if changed:
                    results[file_path] = (changed, content)
    
    return results

def save_fixed_files(results: Dict[str, Tuple[bool, str]], dry_run: bool = False) -> int:
    """保存修复后的文件，返回修复的文件数量"""
    fixed_count = 0
    
    for file_path, (changed, content) in results.items():
        if changed:
            if not dry_run:
                try:
                    with open(file_path, 'w', encoding='utf-8') as f:
                        f.write(content)
                    print(f"已修复: {file_path}")
                except Exception as e:
                    print(f"保存文件 {file_path} 时出错: {str(e)}")
            else:
                print(f"需要修复 (dry run): {file_path}")
            fixed_count += 1
    
    return fixed_count

def main():
    parser = argparse.ArgumentParser(description='修复Python文件中的空格问题')
    parser.add_argument('path', help='要扫描的文件或目录路径')
    parser.add_argument('--dry-run', action='store_true', help='只显示需要修复的文件，不实际修改')
    parser.add_argument('--extensions', default='.py', help='要扫描的文件扩展名，用逗号分隔')
    
    args = parser.parse_args()
    path = args.path
    dry_run = args.dry_run
    extensions = args.extensions.split(',')
    
    if os.path.isfile(path):
        changed, content = process_file(path)
        results = {path: (changed, content)} if changed else {}
    else:
        results = scan_directory(path, extensions)
    
    fixed_count = save_fixed_files(results, dry_run)
    
    if dry_run:
        print(f"\n发现 {fixed_count} 个需要修复的文件。")
    else:
        print(f"\n已修复 {fixed_count} 个文件。")

if __name__ == "__main__":
    main()
