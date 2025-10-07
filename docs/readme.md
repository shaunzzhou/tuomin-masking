  1. 整体架构和流程

   1. 文档预处理：将PDF文件转换为Markdown格式，并提取内容列表。
   2. 实体识别：使用NER（命名实体识别）模型和正则表达式识别敏感信息。
   3. 脱敏处理：将识别出的敏感信息替换为特定格式的占位符。
   4. 结果输出：生成脱敏后的Markdown文件和内容列表文件。

  2. 具体实现细节

  2.1 文档预处理 (PDF -> Markdown)

  在doc_preprocess/pdf2md.py文件中，项目使用了magic_pdf库来处理PDF文件：

   - pdf_to_markdown函数负责将PDF文件转换为Markdown格式。
   - 该函数会判断PDF是文本型还是扫描版（OCR），然后分别使用pipe_txt_mode或pipe_ocr_mode进行处理。
   - 最终输出包含两部分：
     - md_content：完整的Markdown文本
     - content_list_content：一个包含文档内容结构的列表，每个元素包含类型（如"title"或"text"）、内容和页码等信息

  2.2 实体识别

  在Data_Masking/entity_extractors.py 文件中，项目实现了规则+LLM 的实体抽取逻辑：

   - 使用iic/nlp_raner_named-entity-recognition_chinese-base-generic模型来识别中文文本中的命名实体。
   - 支持识别的实体类型包括人名、地名、机构名等。
   - 对于长文本，项目会将其分块处理，以避免处理时出现错误。
   - 除了NER模型，项目还在Data_Masking/maskers/data_masker.py中使用正则表达式来识别特定类型的敏感信息：
     - 手机号和座机号
     - 身份证号
     - 银行卡号
     - 电子邮箱
     - IPv4地址
     - 日期和时间
     - 金额

  2.3 脱敏处理

  在Data_Masking/maskers/data_masker.py和Data_Masking/maskers/document_masker.py文件中，项目实现了脱敏处理：

   - DataMasker类负责文本级别的脱敏：
     - 使用NER模型和正则表达式识别实体
     - 为每个识别出的实体生成唯一的脱敏标记，格式为__MASKED_{entity_type}_{uuid}__
     - 保存实体与脱敏标记之间的映射关系，确保同一实体在不同位置使用相同的脱敏标记
     - 提供恢复脱敏文本的功能

   - DocumentMasker类负责文档级别的脱敏：
     - 处理由pdf2md生成的内容列表
     - 对文档中的每个文本块（标题和正文）分别进行脱敏处理
     - 保证整个文档中相同实体使用相同的脱敏标记

  2.4 映射表持久化

  项目使用pickle将脱敏映射表保存到文件中（默认为masking_map.pkl），这样可以确保：

   - 同一敏感信息在不同文档中被替换为相同的占位符
   - 可以根据映射表恢复原始信息

  3. 总结

  该项目通过以下步骤实现PDF脱敏：

   1. 使用magic_pdf库将PDF文件转换为结构化的Markdown文本和内容列表
   2. 结合NER模型和正则表达式识别文本中的敏感信息
   3. 将识别出的敏感信息替换为统一格式的占位符，并保存映射关系
   4. 输出脱敏后的文档，同时支持通过映射表恢复原始信息

  这种方案的优势在于：
   - 能处理多种类型的PDF文件（文本型和扫描版）
   - 能识别多种类型的敏感信息
   - 保证同一实体在文档中的一致性
   - 支持脱敏后的恢复操作
