#!/usr/bin/env python3
"""
批量修复Python文件的语法问题
主要修复缺少空格导致的语法错误
"""

import os
import re
import sys
from pathlib import Path

def fix_python_syntax(content):
    """修复Python语法问题"""
    lines = content.split('\n')
    fixed_lines = []

    for line in lines:
        # 修复import语句
        line = re.sub(r'import([A-Za-z_])', r'import \1', line)
        line = re.sub(r'from([A-Za-z_.])', r'from \1', line)

        # 修复关键字后缺少空格
        line = re.sub(r'\bclass([A-Za-z_])', r'class \1', line)
        line = re.sub(r'\bdef([A-Za-z_])', r'def \1', line)
        line = re.sub(r'\bif([A-Za-z_(\'])', r'if \1', line)
        line = re.sub(r'\belif([A-Za-z_(\'])', r'elif \1', line)
        line = re.sub(r'\belse([A-Za-z_:\'])', r'else\1', line)
        line = re.sub(r'\bfor([A-Za-z_])', r'for \1', line)
        line = re.sub(r'\bwhile([A-Za-z_(\'])', r'while \1', line)
        line = re.sub(r'\btry([A-Za-z_:])', r'try\1', line)
        line = re.sub(r'\bexcept([A-Za-z_(\'])', r'except \1', line)
        line = re.sub(r'\bfinally([A-Za-z_:])', r'finally\1', line)
        line = re.sub(r'\bwith([A-Za-z_(\'])', r'with \1', line)
        line = re.sub(r'\breturn([A-Za-z_(\'])', r'return \1', line)
        line = re.sub(r'\byield([A-Za-z_(\'])', r'yield \1', line)
        line = re.sub(r'\braise([A-Za-z_(\'])', r'raise \1', line)
        line = re.sub(r'\bassert([A-Za-z_(\'])', r'assert \1', line)
        line = re.sub(r'\basync def([A-Za-z_])', r'async def \1', line)
        line = re.sub(r'\bawait([A-Za-z_(\'])', r'await \1', line)

        # 修复运算符周围的空格
        line = re.sub(r'([A-Za-z_\]\)])=([A-Za-z_\[\(\"\'])', r'\1 = \2', line)
        line = re.sub(r'([A-Za-z_\]\)])\+([A-Za-z_\[\(\"\'])', r'\1 + \2', line)
        line = re.sub(r'([A-Za-z_\]\)])-([A-Za-z_\[\(\"\'])', r'\1 - \2', line)
        line = re.sub(r'([A-Za-z_\]\)])\*([A-Za-z_\[\(\"\'])', r'\1 * \2', line)
        line = re.sub(r'([A-Za-z_\]\)])/([A-Za-z_\[\(\"\'])', r'\1 / \2', line)

        # 修复比较运算符
        line = re.sub(r'([A-Za-z_\]\)])>([A-Za-z_\[\(\"\'])', r'\1 > \2', line)
        line = re.sub(r'([A-Za-z_\]\)])<([A-Za-z_\[\(\"\'])', r'\1 < \2', line)
        line = re.sub(r'([A-Za-z_\]\)])>=([A-Za-z_\[\(\"\'])', r'\1 >= \2', line)
        line = re.sub(r'([A-Za-z_\]\)])<=([A-Za-z_\[\(\"\'])', r'\1 <= \2', line)
        line = re.sub(r'([A-Za-z_\]\)])!=([A-Za-z_\[\(\"\'])', r'\1 != \2', line)
        line = re.sub(r'([A-Za-z_\]\)])==([A-Za-z_\[\(\"\'])', r'\1 == \2', line)

        # 修复逻辑运算符
        line = re.sub(r'\band([A-Za-z_(\'])', r'and \1', line)
        line = re.sub(r'\bor([A-Za-z_(\'])', r'or \1', line)
        line = re.sub(r'\bnot([A-Za-z_(\'])', r'not \1', line)
        line = re.sub(r'\bin([A-Za-z_(\'])', r'in \1', line)
        line = re.sub(r'\bis([A-Za-z_(\'])', r'is \1', line)

        # 修复括号和逗号
        line = re.sub(r',([A-Za-z_\[\(\"\'])', r', \1', line)
        line = re.sub(r':([A-Za-z_\[\(\"\'])', r': \1', line)

        # 修复数字小数点问题（避免 .2f 这样的格式化字符串被误改）
        line = re.sub(r'(\d)\.(\d)', r'\1.\2', line)

        # 修复函数调用的as关键字
        line = re.sub(r'\bas([A-Za-z_])', r'as \1', line)

        fixed_lines.append(line)

    return '\n'.join(fixed_lines)

def fix_file(file_path):
    """修复单个文件"""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()

        fixed_content = fix_python_syntax(content)

        # 只有内容发生变化时才写入
        if fixed_content != content:
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(fixed_content)
            print(f"已修复: {file_path}")
            return True
        else:
            print(f"无需修复: {file_path}")
            return False
    except Exception as e:
        print(f"修复失败 {file_path}: {e}")
        return False

def main():
    """主函数"""
    src_dir = Path("src")
    if not src_dir.exists():
        print("src目录不存在")
        return

    fixed_count = 0
    total_count = 0

    # 遍历所有Python文件
    for py_file in src_dir.rglob("*.py"):
        total_count += 1
        if fix_file(py_file):
            fixed_count += 1

    print(f"\n修复完成: 共检查 {total_count} 个文件，修复了 {fixed_count} 个文件")

if __name__ == "__main__":
    main()