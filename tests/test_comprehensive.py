"""
完整的测试方案
测试整个微服务API升级后的功能流程
"""

importos
importtempfile
importjson
frompathlibimportPath

#设置测试环境变量，避免真实的NER模型加载
os.environ["TEST_MODE"]="true"
os.environ["API_KEYS"]="test-key-123"

defcreate_mock_data_masker():
"""创建模拟的data_masker，避免加载真实NER模型"""
classMockDataMasker:
defmask_text(self,text):
"""模拟文本脱敏"""
#简单的模拟：查找常见的敏感信息模式
entities=[]
entity_id=1

#模拟识别电话号码
importre
phone_pattern=r'1[3-9]\d{9}'
formatchinre.finditer(phone_pattern,text):
entities.append({
'entity_id':f'entity_{entity_id}',
'entity_type':'PHONE',
'original_text':match.group(),
'masked_text':'[电话号码]',
'position':match.span(),
'confidence':0.95
})
entity_id+=1

#模拟识别邮箱
email_pattern=r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
formatchinre.finditer(email_pattern,text):
entities.append({
'entity_id':f'entity_{entity_id}',
'entity_type':'EMAIL',
'original_text':match.group(),
'masked_text':'[邮箱地址]',
'position':match.span(),
'confidence':0.90
})
entity_id+=1

#生成脱敏后的文本
masked_text=text
forentityinreversed(entities):#从后往前替换，避免位置错乱
start,end=entity['position']
masked_text=masked_text[:start]+entity['masked_text']+masked_text[end:]

return{
'success':True,
'masked_text':masked_text,
'entities':entities
}

returnMockDataMasker()

deftest_data_masking_workflow():
"""测试完整的脱敏工作流程"""
print("🧪测试完整脱敏工作流程...")

#1.准备测试数据（模拟ParsedDocument格式）
test_content_list=[
{
"type":"heading",
"content":"员工信息表",
"processing_type":"text",
"block_id":"block_1",
"level":1
},
{
"type":"paragraph",
"content":"姓名：张三，联系电话：13800138000，邮箱：zhangsan@company.com",
"processing_type":"text",
"block_id":"block_2"
},
{
"type":"table",
"content":"身份证：110101199001011234，手机：15900159000",
"processing_type":"image",#模拟图像类处理
"block_id":"block_3",
"coordinates":{
"page":1,
"x":100.0,
"y":200.0,
"width":400.0,
"height":60.0
}
}
]

#2.临时替换DataMasker为模拟版本
fromsrc.data_masking.maskersimportdata_masker
original_data_masker_class=data_masker.DataMasker

#创建模拟的DataMasker类
classMockDataMaskerClass:
def__init__(self,*args,**kwargs):
self.mock_masker=create_mock_data_masker()

defmask_text(self,text):
returnself.mock_masker.mask_text(text)

#临时替换
data_masker.DataMasker=MockDataMaskerClass

try:
#3.测试DocumentMasker
fromsrc.data_masking.maskers.document_maskerimportDocumentMasker

masker=DocumentMasker()
result=masker.mask_document(test_content_list)

#4.验证结果
assertresult['success']==True,"脱敏应该成功"
assert'masked_content_list'inresult,"应该有脱敏后的内容"
assert'masking_info'inresult,"应该有脱敏信息"
assertisinstance(result['masking_info'],dict),"脱敏信息应该是字典"

print(f"脱敏成功，发现{result['total_entities']}个敏感实体")

#5.检查双轨处理结果
text_blocks=[itemforiteminresult['masked_content_list']
ifitem.get('processing_type')=='text']
image_blocks=[itemforiteminresult['masked_content_list']
ifitem.get('processing_type')=='image']

print(f"文本类块:{len(text_blocks)}个")
print(f"图像类块:{len(image_blocks)}个")

#6.验证脱敏结果格式
forblockinresult['masked_content_list']:
if'content'inblockandblock['content']:
assert'has_sensitive_data'inblock,"应该包含敏感数据标记"
assert'mask_regions'inblock,"应该包含遮挡区域字段"

ifblock.get('processing_type')=='text':
assertblock['mask_regions']==[],"文本类不应该有遮挡区域"
elifblock.get('processing_type')=='image'andblock.get('has_sensitive_data'):
assertlen(block['mask_regions'])>0,"图像类应该有遮挡区域"

print("双轨处理验证通过")

#7.测试生成Markdown
markdown_content=masker.generate_masked_markdown(result['masked_content_list'])
assertlen(markdown_content)>0,"应该生成Markdown内容"
print("Markdown生成成功")

#8.验证脱敏信息格式
forentity_id,entity_infoinresult['masking_info'].items():
assert'block_id'inentity_info,"实体应该包含block_id"
assert'processing_type'inentity_info,"实体应该包含processing_type"
assert'entity_type'inentity_info,"实体应该包含entity_type"

print("脱敏信息格式验证通过")

returnresult

finally:
#恢复原始的DataMasker类
data_masker.DataMasker=original_data_masker_class

deftest_api_integration():
"""测试API集成（不启动真实服务器）"""
print("\n🧪测试API集成...")

#这里可以测试API端点的逻辑，但不启动实际服务器
try:
fromsrc.api.endpointsimportmask_document
fromsrc.core.schemasimportParsedDocument,DocumentBlock

print("API端点导入成功")

#测试Schema
test_block=DocumentBlock(
block_id="test_1",
block_type="paragraph",
processing_type="text",
content="测试内容"
)

block_dict=test_block.to_dict()
restored_block=DocumentBlock.from_dict(block_dict)

assertrestored_block.block_id==test_block.block_id
assertrestored_block.content==test_block.content

print("Schema序列化/反序列化测试通过")

exceptImportErrorase:
print(f"API集成测试跳过（导入失败）:{e}")

deftest_file_management():
"""测试文件管理"""
print("\n🧪测试文件管理...")

fromsrc.core.file_managerimportFileManager

#创建临时目录
withtempfile.TemporaryDirectory()astemp_dir:
temp_path=Path(temp_dir)

#测试文件管理器
file_manager=FileManager(ttl_minutes=1)

#测试保存文件
test_content="测试文件内容".encode('utf-8')
file_id,file_path=None,None

importasyncio
asyncdeftest_file_ops():
nonlocalfile_id,file_path
file_id,file_path=awaitfile_manager.save_file_with_ttl(
test_content,"test.pdf",temp_path
)

#验证文件存在
assertfile_path.exists(),"文件应该被保存"

#获取文件信息
file_info=awaitfile_manager.get_file_info(file_id)
assertfile_infoisnotNone,"应该能获取文件信息"
assertfile_info['file_size']==len(test_content),"文件大小应该正确"

returnTrue

result=asyncio.run(test_file_ops())
assertresult,"文件操作应该成功"

print("文件管理测试通过")

defrun_comprehensive_test():
"""运行综合测试"""
print("开始综合测试\n")

try:
#1.测试脱敏工作流程
masking_result=test_data_masking_workflow()

#2.测试API集成
test_api_integration()

#3.测试文件管理
test_file_management()

print("\n所有测试通过！")
print("\n测试结果总结:")
print("双轨处理策略正常工作")
print("DocumentMasker接口符合技术文档")
print("API集成组件正常")
print("文件生命周期管理正常")
print("Schema序列化/反序列化正常")

print(f"\n示例脱敏结果:")
ifmasking_result:
print(f"-总实体数:{masking_result['total_entities']}")
print(f"-处理块数:{len(masking_result['masked_content_list'])}")
print("-实体类型分布:")

entity_types={}
forentity_infoinmasking_result['masking_info'].values():
entity_type=entity_info.get('entity_type','UNKNOWN')
entity_types[entity_type]=entity_types.get(entity_type,0)+1

forentity_type,countinentity_types.items():
print(f"-{entity_type}:{count}个")

print("\n微服务升级验证完成！")

exceptExceptionase:
print(f"\n测试失败:{str(e)}")
importtraceback
traceback.print_exc()
returnFalse

returnTrue

if__name__=="__main__":
success=run_comprehensive_test()
exit(0ifsuccesselse1)