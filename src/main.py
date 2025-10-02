"""
文档脱敏工具主程序
提供命令行接口和Web服务
"""

import os
import sys
import argparse
import logging
from pathlib import Path
from dotenv import load_dotenv

# 添加项目根目录到Python路径
project_root = str(Path(__file__).parent.parent)
sys.path.insert(0, project_root)

from src.doc_preprocess.pdf2md import process_pdf_file
from src.data_masking.maskers.document_masker import DocumentMasker
from src.web_app import app

# 加载环境变量
load_dotenv()

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s-%(name)s-%(levelname)s-%(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('document_masking.log')
    ]
)

logger = logging.getLogger(__name__)


def process_single_file(input_file: str, output_dir: str = None, action: str = "mask"):
    """
    处理单个文件

    Args:
        input_file: 输入文件路径
        output_dir: 输出目录
        action: 操作类型("mask"或"unmask")
    """
    try:
        if not os.path.exists(input_file):
            logger.error(f"文件不存在: {input_file}")
            return False

        if output_dir is None:
            output_dir = os.path.dirname(input_file)

        os.makedirs(output_dir, exist_ok=True)

        if action == "mask":
            # 脱敏处理
            logger.info(f"开始脱敏处理: {input_file}")

            # 1. PDF转Markdown
            pdf_result = process_pdf_file(input_file, output_dir)
            if not pdf_result['success']:
                logger.error(f"PDF转换失败: {pdf_result['message']}")
                return False

            # 2. 文档脱敏
            document_masker = DocumentMasker()
            content_list = pdf_result['content_list_content']
            mask_result = document_masker.mask_document(content_list)

            if not mask_result['success']:
                logger.error(f"文档脱敏失败: {mask_result['message']}")
                return False

            # 3. 生成脱敏后的Markdown
            base_name = Path(input_file).stem
            masked_markdown = document_masker.generate_masked_markdown(mask_result['masked_content_list'])

            # 4. 保存结果
            masked_md_file = os.path.join(output_dir, f"{base_name}_masked.md")
            with open(masked_md_file, 'w', encoding='utf-8') as f:
                f.write(masked_markdown)

            # 5. 保存脱敏信息
            import json
            masking_info_file = os.path.join(output_dir, f"{base_name}_masking_info.json")
            with open(masking_info_file, 'w', encoding='utf-8') as f:
                json.dump(mask_result['masking_info'], f, ensure_ascii=False, indent=2)

            # 6. 生成脱敏报告
            report_file = os.path.join(output_dir, f"{base_name}_masking_report.txt")
            document_masker.export_masking_report(mask_result['masking_info'], report_file)

            logger.info(f"脱敏处理完成: ")
            logger.info(f"原始Markdown: {pdf_result.get('md_file_path', 'N/A')}")
            logger.info(f"脱敏Markdown: {masked_md_file}")
            logger.info(f"脱敏信息: {masking_info_file}")
            logger.info(f"脱敏报告: {report_file}")
            logger.info(f"处理实体数: {mask_result['total_entities']}")

            return True

        elif action == "unmask":
            # 恢复处理
            logger.info(f"开始恢复处理: {input_file}")

            base_name = Path(input_file).stem
            masking_info_file = os.path.join(output_dir, f"{base_name}_masking_info.json")

            if not os.path.exists(masking_info_file):
                logger.error(f"未找到脱敏信息文件: {masking_info_file}")
                return False

            # 查找脱敏后的Markdown文件
            masked_md_file = os.path.join(output_dir, f"{base_name}_masked.md")
            if not os.path.exists(masked_md_file):
                logger.error(f"未找到脱敏后的Markdown文件: {masked_md_file}")
                return False

            # 读取脱敏后的Markdown
            with open(masked_md_file, 'r', encoding='utf-8') as f:
                masked_markdown = f.read()

            # 恢复文档
            document_masker = DocumentMasker()
            unmasked_markdown = document_masker.data_masker.unmask_text(masked_markdown)

            # 保存恢复后的文档
            unmasked_md_file = os.path.join(output_dir, f"{base_name}_unmasked.md")
            with open(unmasked_md_file, 'w', encoding='utf-8') as f:
                f.write(unmasked_markdown)

            logger.info(f"恢复处理完成: ")
            logger.info(f"恢复Markdown: {unmasked_md_file}")

            return True

        else:
            logger.error(f"无效的操作类型: {action}")
            return False

    except Exception as e:
        logger.error(f"处理文件失败: {str(e)}")
        return False


def process_batch(input_dir: str, output_dir: str = None, action: str = "mask"):
    """
    批量处理文件

    Args:
        input_dir: 输入目录
        output_dir: 输出目录
        action: 操作类型
    """
    try:
        if not os.path.exists(input_dir):
            logger.error(f"输入目录不存在: {input_dir}")
            return False

        if output_dir is None:
            output_dir = input_dir

        os.makedirs(output_dir, exist_ok=True)

        # 查找所有PDF文件
        pdf_files = list(Path(input_dir).glob("*.pdf"))

        if not pdf_files:
            logger.warning(f"在目录{input_dir}中未找到PDF文件")
            return True

        logger.info(f"找到{len(pdf_files)}个PDF文件")

        success_count = 0
        for pdf_file in pdf_files:
            logger.info(f"处理文件: {pdf_file.name}")

            if process_single_file(str(pdf_file), output_dir, action):
                success_count += 1
                logger.info(f"文件处理成功: {pdf_file.name}")
            else:
                logger.error(f"文件处理失败: {pdf_file.name}")

        logger.info(f"批量处理完成: {success_count}/{len(pdf_files)}个文件处理成功")
        return success_count == len(pdf_files)

    except Exception as e:
        logger.error(f"批量处理失败: {str(e)}")
        return False


def start_web_server(host: str = "0.0.0.0", port: int = 8000, debug: bool = False):
    """
    启动Web服务器

    Args:
        host: 主机地址
        port: 端口号
        debug: 调试模式
    """
    try:
        import uvicorn

        logger.info(f"启动Web服务器: http://{host}:{port}")
        uvicorn.run(
            "web_app:app",
            host=host,
            port=port,
            reload=debug,
            log_level="info"
        )

    except Exception as e:
        logger.error(f"启动Web服务器失败: {str(e)}")
        sys.exit(1)


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description="文档脱敏工具")
    parser.add_argument("--version", action="version", version="1.0.0")

    subparsers = parser.add_subparsers(dest="command", help="可用命令")

    # 单文件处理命令
    file_parser = subparsers.add_parser("file", help="处理单个文件")
    file_parser.add_argument("input_file", help="输入文件路径")
    file_parser.add_argument("-o", "--output", help="输出目录")
    file_parser.add_argument("-a", "--action", choices=["mask", "unmask"], default="mask", help="操作类型")

    # 批量处理命令
    batch_parser = subparsers.add_parser("batch", help="批量处理文件")
    batch_parser.add_argument("input_dir", help="输入目录")
    batch_parser.add_argument("-o", "--output", help="输出目录")
    batch_parser.add_argument("-a", "--action", choices=["mask", "unmask"], default="mask", help="操作类型")

    # Web服务器命令
    web_parser = subparsers.add_parser("web", help="启动Web服务器")
    web_parser.add_argument("-H", "--host", default="0.0.0.0", help="主机地址")
    web_parser.add_argument("-p", "--port", type=int, default=8000, help="端口号")
    web_parser.add_argument("-d", "--debug", action="store_true", help="调试模式")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return

    try:
        if args.command == "file":
            success = process_single_file(args.input_file, args.output, args.action)
            sys.exit(0 if success else 1)

        elif args.command == "batch":
            success = process_batch(args.input_dir, args.output, args.action)
            sys.exit(0 if success else 1)

        elif args.command == "web":
            start_web_server(args.host, args.port, args.debug)

    except KeyboardInterrupt:
        logger.info("程序被用户中断")
        sys.exit(0)
    except Exception as e:
        logger.error(f"程序执行失败: {str(e)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
