#!/usr/bin/envpython3
"""
测试图像处理工作流
"""

importasyncio
importos
importsys
importlogging
frompathlibimportPath
fromdotenvimportload_dotenv

#添加项目路径到sys.path
sys.path.insert(0,'/Users/nigelleong/Downloads/tuomin')

#加载环境变量
env_path=Path('/Users/nigelleong/Downloads/tuomin')/'.env'
load_dotenv(env_path)

fromsrc.doc_preprocess.parser_routerimportProcessingRouter

#配置日志
logging.basicConfig(level=logging.INFO)

asyncdeftest_image_processing():
"""测试图像处理工作流"""

#测试图像文件路径
image_path="/Users/nigelleong/Downloads/tuomin/debug_page_1.png"
output_dir="/Users/nigelleong/Downloads/tuomin/data/test_output"

print("测试图像处理工作流")
print(f"图像文件:{image_path}")
print(f"输出目录:{output_dir}")
print("="*60)

#检查环境变量
print("环境变量检查:")
print(f"PADDLE_OCR_API_URL:{os.getenv('PADDLE_OCR_API_URL','未设置')}")
print(f"PADDLE_OCR_API_KEY:{'已设置'ifos.getenv('PADDLE_OCR_API_KEY')else'未设置'}")
print()

#检查文件是否存在
ifnotos.path.exists(image_path):
print(f"图像文件不存在:{image_path}")
return

#创建输出目录
os.makedirs(output_dir,exist_ok=True)

try:
#初始化路由器
router=ProcessingRouter()

#获取路由策略
strategy=router.get_routing_strategy(image_path)
print("路由策略:")
forkey,valueinstrategy.items():
print(f"{key}:{value}")
print()

#处理图像文件
print("开始处理图像...")
parsed_doc=awaitrouter.route_document(image_path,output_dir)

print("\n图像处理完成!")
print(f"处理结果:")
print(f"成功:{parsed_doc.success}")
print(f"文本块数量:{len(parsed_doc.document_blocks)}")
print(f"文档信息:{parsed_doc.document_info}")
print(f"处理统计:{parsed_doc.processing_stats}")

ifparsed_doc.warnings:
print(f"警告信息:{parsed_doc.warnings}")

#显示提取的文本内容
print(f"\n提取的文本内容:")
print("-"*40)
fori,blockinenumerate(parsed_doc.document_blocks[:10]):#只显示前10个块
print(f"Block{i+1}({block.block_type}):")
print(f"置信度:{block.confidence:.3f}")
print(f"内容:'{block.content[:100]}{'...'iflen(block.content)>100else''}'")
ifblock.coordinates:
print(f"坐标:{block.coordinates}")
print()

iflen(parsed_doc.document_blocks)>10:
print(f"...还有{len(parsed_doc.document_blocks)-10}个文本块")

exceptExceptionase:
print(f"图像处理失败:{str(e)}")
importtraceback
traceback.print_exc()

if__name__=="__main__":
asyncio.run(test_image_processing())