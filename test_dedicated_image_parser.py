#!/usr/bin/envpython3
"""
测试专用的PaddleOCR图像解析器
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

fromsrc.doc_preprocess.paddleocr_image_parserimportPaddleOCRImageParser
fromsrc.doc_preprocess.parser_routerimportProcessingRouter

#配置日志
logging.basicConfig(level=logging.INFO)

asyncdeftest_dedicated_image_parser():
"""测试专用的PaddleOCR图像解析器"""

#测试图像文件路径
image_path="/Users/nigelleong/Downloads/tuomin/debug_page_1.png"

print("测试专用PaddleOCR图像解析器")
print(f"图像文件:{image_path}")
print("="*70)

#检查环境变量
print("环境变量检查:")
print(f"PADDLE_OCR_API_URL:{os.getenv('PADDLE_OCR_API_URL','未设置')}")
print(f"PADDLE_OCR_API_KEY:{'已设置'ifos.getenv('PADDLE_OCR_API_KEY')else'未设置'}")
print()

#检查文件是否存在
ifnotos.path.exists(image_path):
print(f"图像文件不存在:{image_path}")
return

try:
#1.测试专用图像解析器
print("测试1:专用PaddleOCR图像解析器")
print("-"*40)

image_parser=PaddleOCRImageParser()

#显示解析器信息
parser_stats=image_parser.get_processing_stats()
print("解析器信息:")
forkey,valueinparser_stats.items():
print(f"{key}:{value}")
print()

#验证配置
config_valid=image_parser.validate_config()
print(f"配置验证:{'通过'ifconfig_validelse'失败'}")

ifconfig_valid:
#处理图像
parsed_doc=awaitimage_parser.parse_image(image_path)

print(f"\n专用图像解析器处理完成!")
print(f"处理结果:")
print(f"成功:{parsed_doc.success}")
print(f"文本块数量:{len(parsed_doc.document_blocks)}")
print(f"处理统计:{parsed_doc.processing_stats}")

#显示前5个文本块
print(f"\n提取的文本内容(前5个):")
print("-"*50)
fori,blockinenumerate(parsed_doc.document_blocks[:5]):
print(f"Block{i+1}({block.block_type}):")
print(f"ID:{block.block_id}")
print(f"置信度:{block.confidence:.3f}")
print(f"内容:'{block.content[:60]}{'...'iflen(block.content)>60else''}'")
ifblock.coordinates:
print(f"坐标:x={block.coordinates['x']},y={block.coordinates['y']},"
f"w={block.coordinates['width']},h={block.coordinates['height']}")
print(f"元数据:{block.metadata}")
print()

print("\n"+"="*70)

#2.测试路由器集成
print("测试2:路由器集成测试")
print("-"*40)

router=ProcessingRouter()

#获取路由策略
strategy=router.get_routing_strategy(image_path)
print("路由策略:")
forkey,valueinstrategy.items():
print(f"{key}:{value}")
print()

#通过路由器处理
output_dir="/Users/nigelleong/Downloads/tuomin/data/test_output"
os.makedirs(output_dir,exist_ok=True)

parsed_doc_router=awaitrouter.route_document(image_path,output_dir)

print(f"\n路由器处理完成!")
print(f"处理结果:")
print(f"成功:{parsed_doc_router.success}")
print(f"文本块数量:{len(parsed_doc_router.document_blocks)}")
print(f"文档信息:{parsed_doc_router.document_info}")
print(f"处理统计:{parsed_doc_router.processing_stats}")

#比较两种方法的结果
print(f"\n结果对比:")
print(f"专用解析器文本块数:{len(parsed_doc.document_blocks)}")
print(f"路由器文本块数:{len(parsed_doc_router.document_blocks)}")
print(f"专用解析器平均置信度:{parsed_doc.processing_stats['text_extraction_confidence']:.3f}")
print(f"路由器平均置信度:{parsed_doc_router.processing_stats['text_extraction_confidence']:.3f}")

exceptExceptionase:
print(f"测试失败:{str(e)}")
importtraceback
traceback.print_exc()

if__name__=="__main__":
asyncio.run(test_dedicated_image_parser())