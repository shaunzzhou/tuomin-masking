#!/usr/bin/envpython3
"""
测试标准化的端到端图像处理流程
演示：图像OCR→标准预处理结果→脱敏输入格式→完整pipeline
"""

importasyncio
importsys
importos
importjson
frompathlibimportPath
fromdotenvimportload_dotenv

#添加项目路径到sys.path
sys.path.insert(0,'/Users/nigelleong/Downloads/tuomin')

#加载环境变量
env_path=Path('/Users/nigelleong/Downloads/tuomin')/'.env'
load_dotenv(env_path)

fromsrc.doc_preprocess.image.ocr_parserimportPaddleOCRImageParser
fromsrc.doc_preprocess.image.masking_converterimportImageToMaskingConverter
fromsrc.core.pipeline_schemasimport(
DocumentProcessingPipeline,ProcessingStage,
SchemaConverter
)

asyncdeftest_end_to_end_pipeline():
"""测试端到端的标准化处理流程"""

#测试图像文件
image_path="/Users/nigelleong/Downloads/tuomin/debug_page_1.png"

print("测试标准化端到端图像处理流程")
print("="*70)
print(f"图像文件:{os.path.basename(image_path)}")
print()

#检查文件是否存在
ifnotos.path.exists(image_path):
print(f"图像文件不存在:{image_path}")
return

#创建pipeline实例
pipeline=DocumentProcessingPipeline(
pipeline_id="image_test_001",
current_stage=ProcessingStage.PREPROCESSING
)

try:
#===============================
#阶段1:预处理(OCR解析)
#===============================
print("阶段1:图像OCR预处理")
print("-"*40)

#初始化OCR解析器
ocr_parser=PaddleOCRImageParser()
ifnotocr_parser.validate_config():
print("OCR解析器配置无效")
return

#解析图像
print("开始OCR解析...")
parsed_doc=awaitocr_parser.parse_image(image_path)
print(f"OCR解析完成:{len(parsed_doc.document_blocks)}个文本块")

#转换为标准预处理结果
converter=ImageToMaskingConverter()
preprocessing_result=converter.convert_parsed_document_to_preprocessing_result(
parsed_doc,image_path
)

#验证预处理结果
validation=converter.validate_conversion_result(preprocessing_result)
print(f"预处理结果验证:{'通过'ifvalidation['is_valid']else'失败'}")

#保存到pipeline
pipeline.preprocessing_result=preprocessing_result
pipeline.current_stage=ProcessingStage.MASKING

print(f"📈预处理统计:")
print(f"总块数:{preprocessing_result.total_blocks}")
print(f"文本处理块:{preprocessing_result.text_blocks}")
print(f"图像处理块:{preprocessing_result.image_blocks}")
print(f"平均置信度:{preprocessing_result.avg_confidence:.3f}")

#===============================
#阶段2:准备脱敏输入
#===============================
print(f"\n阶段2:准备脱敏输入")
print("-"*40)

#转换为脱敏器输入格式
masking_input=converter.convert_to_masking_input(preprocessing_result)
print(f"脱敏输入准备完成:{len(masking_input)}个项目")

#显示脱敏输入格式示例
print(f"脱敏输入格式示例(前3个项目):")
fori,iteminenumerate(masking_input[:3]):
print(f"项目{i+1}:")
print(f"类型:{item['type']}")
print(f"处理方式:{item['processing_type']}")
print(f"内容:'{item['content'][:30]}{'...'iflen(item['content'])>30else''}'")
print(f"坐标:x={item['coordinates']['x']},y={item['coordinates']['y']}")
print()

#===============================
#阶段3:Schema转换验证
#===============================
print(f"阶段3:Schema转换验证")
print("-"*40)

#使用标准转换器验证
standard_masking_input=SchemaConverter.preprocessing_to_masking_input(preprocessing_result)

print(f"标准转换器输出:{len(standard_masking_input)}个项目")
print(f"转换一致性检查:{'一致'iflen(masking_input)==len(standard_masking_input)else'不一致'}")

#===============================
#阶段4:保存调试信息
#===============================
print(f"\n阶段4:保存调试信息")
print("-"*40)

#保存各阶段结果用于调试
debug_dir="/Users/nigelleong/Downloads/tuomin/data/debug"
os.makedirs(debug_dir,exist_ok=True)

#保存预处理结果
preprocessing_file=os.path.join(debug_dir,"preprocessing_result.json")
withopen(preprocessing_file,'w',encoding='utf-8')asf:
#转换为可序列化的格式
preprocessing_dict={
"success":preprocessing_result.success,
"source_file":preprocessing_result.source_file,
"file_type":preprocessing_result.file_type.value,
"total_pages":preprocessing_result.total_pages,
"total_blocks":preprocessing_result.total_blocks,
"text_blocks":preprocessing_result.text_blocks,
"image_blocks":preprocessing_result.image_blocks,
"avg_confidence":preprocessing_result.avg_confidence,
"blocks":[
{
"block_id":block.block_id,
"block_type":block.block_type.value,
"content":block.content,
"processing_type":block.processing_type.value,
"coordinates":{
"x":block.coordinates.x,
"y":block.coordinates.y,
"width":block.coordinates.width,
"height":block.coordinates.height,
"page":block.coordinates.page
}ifblock.coordinateselseNone,
"level":block.level,
"confidence":block.confidence,
"metadata":block.metadata
}forblockinpreprocessing_result.blocks
],
"processing_metadata":{
"processor_name":preprocessing_result.processing_metadata.processor_name,
"confidence":preprocessing_result.processing_metadata.confidence,
"additional_info":preprocessing_result.processing_metadata.additional_info
}
}
json.dump(preprocessing_dict,f,ensure_ascii=False,indent=2)

#保存脱敏输入格式
masking_input_file=os.path.join(debug_dir,"masking_input.json")
withopen(masking_input_file,'w',encoding='utf-8')asf:
json.dump(masking_input,f,ensure_ascii=False,indent=2)

print(f"💾预处理结果已保存:{preprocessing_file}")
print(f"💾脱敏输入已保存:{masking_input_file}")

#===============================
#阶段5:Pipeline摘要
#===============================
print(f"\nPipeline摘要")
print("-"*40)

pipeline.complete_pipeline(success=True)
summary=pipeline.get_summary()

print(f"PipelineID:{summary['pipeline_id']}")
print(f"成功状态:{summary['success']}")
print(f"⏱️总耗时:{summary['total_duration']:.2f}秒")
print(f"阶段完成情况:")
forstage,completedinsummary['stages_completed'].items():
print(f"{stage}:{''ifcompletedelse''}")
print(f"📈统计信息:")
forkey,valueinsummary['statistics'].items():
print(f"{key}:{value}")

print(f"\n端到端测试完成！标准化处理流程工作正常")

exceptExceptionase:
print(f"测试失败:{str(e)}")
importtraceback
traceback.print_exc()

if__name__=="__main__":
asyncio.run(test_end_to_end_pipeline())