"""
Web界面路由-只负责Web界面相关的路由
使用app.py中的统一组件
"""

import os
import json
import logging
from typingimport Dict, Any, Optional
from pathlibimport Path

from fastapiimport APIRouter, File, UploadFile, HTTPException, Form, Request
from fastapi.responsesimport HTMLResponse, FileResponse, JSONResponse
from fastapi.templatingimport Jinja2Templates

logger = logging.getLogger(__name__)

#创建Web路由器
router = APIRouter(tags = ["WebInterface"])

#模板配置
templates = Jinja2Templates(directory = "templates")

def get_app_components():
"""获取应用组件-从app.py导入"""
try:
import app
return app.get_app_components()
except ImportError:
raise RuntimeError("无法获取应用组件，请确保应用已正确初始化")

@router.get("/", response_class = HTMLResponse)
as yncdefindex(request: Request):
"""首页"""
return templates.TemplateResponse("in dex.html",{"request": request})

@router.post("/upload")
as yncdefupload_file(request: Request, file: UploadFile = File(...)):
"""处理文件上传"""
try:
#获取应用组件
components = get_app_components()
document_masker = components.document_masker

if not file.filename.endswith('.pdf'):
raise HTTPException(status_code=400, detail = "仅支持PDF文件")

#保存上传的文件
upload_dir = Path("uploads")
upload_dir.mkdir(exist_ok = True)

file_path = upload_dir / file.filename
with open(file_path, "wb")as buffer:
content = await file.read()
buffer.write(content)

logger.in fo(f"文件上传成功:{file.filename}")

return JSONResponse({
"success": True,
"message": "文件上传成功",
"filename": file.filename
})

except Exceptionase:
logger.error(f"文件上传失败:{str(e)}")
raise HTTPException(status_code=500, detail = f"文件上传失败:{str(e)}")

@router.get("/health")
as yncdefhealth_check():
"""健康检查"""
try:
components = get_app_components()
return{
"status": "healthy",
"components":{
"document_masker": components.document_maskerisnotNone,
"file_manager": components.file_managerisnotNone,
"docling_parser": components.docling_parserisnotNone
}
}
except Exceptionase:
return{"status": "unhealthy", "error": str(e)}