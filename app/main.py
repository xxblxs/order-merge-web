"""工单截图拼接 Web 应用"""

import io
import json
import zipfile

from PIL import Image
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import HTMLResponse, StreamingResponse

from .services.merger import merge
from .services.ocr import ocr_image

app = FastAPI(title="工单截图拼接工具")


@app.get("/", response_class=HTMLResponse)
async def index():
    with open("app/templates/index.html", "r", encoding="utf-8") as f:
        return f.read()


@app.post("/api/merge")
async def api_merge(
    images: list[UploadFile] = File(...),
    mapping: str = Form(...),
):
    """接收图片和映射关系，返回拼接后的 ZIP 文件。"""
    mapping_data = json.loads(mapping)

    files = {}
    for img in images:
        files[img.filename] = await img.read()

    results = merge(files, mapping_data)

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for filename, data in results:
            zf.writestr(filename, data)
    zip_buf.seek(0)

    return StreamingResponse(
        zip_buf,
        media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename=merged.zip"},
    )


@app.post("/api/ocr")
async def api_ocr(image: UploadFile = File(...)):
    """对单张图片做 OCR，返回类型和工单号。"""
    data = await image.read()
    img = Image.open(io.BytesIO(data))
    result = ocr_image(img)
    return result
