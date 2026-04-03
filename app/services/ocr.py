"""OCR 识别服务 - 多后端通用版本

后端优先级（auto 模式）：
1. zhipu     — 智谱 GLM-5V-Turbo 视觉模型（推荐，便宜、通用、支持任意汽车系统）
2. anthropic — Claude Vision
3. openai    — GPT-4o Vision
4. tesseract — 本地 OCR 兜底（仅支持已适配的丰田/保时捷）

用法：
  设置环境变量 ZHIPU_API_KEY / ANTHROPIC_API_KEY / OPENAI_API_KEY 中的任一个。
  也可通过 LLM_BACKEND 强制指定后端。
"""

import base64
import io
import json
import os
import re
import logging
from typing import List

from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

# ============================================================
# 配置（通过环境变量设置）
# ============================================================

LLM_BACKEND = os.environ.get("LLM_BACKEND", "auto")
ZHIPU_API_KEY = os.environ.get("ZHIPU_API_KEY", "")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")

ZHIPU_BASE_URL = os.environ.get("ZHIPU_BASE_URL", "https://open.bigmodel.cn")
ANTHROPIC_BASE_URL = os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com")
OPENAI_BASE_URL = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com")

# ============================================================
# 通用 Prompt — 让 LLM 看图分析
# ============================================================

ANALYSIS_PROMPT = """你是一个汽车维修工单截图分析助手。

## 任务
1. 判断截图类型
2. 提取页面中用于唯一标识每条维修记录的订单号/工单号

## 页面类型判断规则
- **list**：工单列表页 — 以表格形式显示多条维修记录，每行有一个唯一的订单号
- **detail**：工单详情页 — 展示单条维修记录的完整信息（维修项目、零件、工时等）
- **config**：车辆配置页 — 仅展示车辆参数信息（颜色、轮毂、内饰等），没有维修记录
- **unknown**：无法识别

## 订单号提取规则（非常重要！）
不同系统的订单号格式不同，请根据实际页面内容提取：

**保时捷 PCSS 系统：**
- 列表页：提取"DMS 订单号"列的值，格式如 SRV_960_26_A00084、SRV_002_21_010662
- 详情页：提取"修理订单号 / DMS"字段中的 SRV 开头的编号（如 A00908 / SRV_960_25_A00908 中提取 SRV_960_25_A00908）
- 注意：不要提取作业ID（ZEUR03_xxx）、经销商编号（7000960）等其他编号

**丰田 DMS 系统：**
- 列表页：提取"工单号 No."列的值，格式如 S31312275573
- 详情页：提取"工单号"字段的值

**其他系统：** 请识别并提取用于唯一标识维修工单的编号。

## 输出格式
严格返回 JSON（不要包含任何其他文字、不要加 markdown 标记）：
{
  "type": "list 或 detail 或 config 或 unknown",
  "system": "系统名称，如 保时捷PCSS、丰田DMS、宝马ISTA 等",
  "order_ids": ["订单号1", "订单号2"],
  "reason": "简要判断依据"
}"""


# ============================================================
# 工具函数
# ============================================================

def _image_to_base64(img: Image.Image, max_size: int = 1568) -> str:
    """将图片缩小并转为 base64 字符串。"""
    if max(img.width, img.height) > max_size:
        ratio = max_size / max(img.width, img.height)
        img = img.resize(
            (int(img.width * ratio), int(img.height * ratio)),
            Image.LANCZOS,
        )
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def _parse_llm_json(text: str) -> dict:
    """从 LLM 响应文本中解析 JSON。"""
    text = text.strip()
    # 去除 markdown code fence
    if text.startswith("```"):
        text = re.sub(r'^```(?:json)?\s*', '', text)
        text = re.sub(r'\s*```$', '', text)
    try:
        r = json.loads(text)
        return {
            'type': r.get('type', 'unknown'),
            'system': r.get('system', 'unknown'),
            'order_ids': r.get('order_ids', []),
            'reason': r.get('reason', ''),
        }
    except json.JSONDecodeError:
        logger.warning("JSON parse failed: %s", text[:300])
        return {
            'type': 'unknown',
            'system': 'unknown',
            'order_ids': [],
            'reason': 'JSON parse error',
        }


# ============================================================
# 后端 1：智谱 GLM-5V-Turbo（推荐）
# ============================================================

def _analyze_with_zhipu(img: Image.Image) -> dict:
    """调用智谱 GLM-5V-Turbo 视觉模型。"""
    import httpx

    b64 = _image_to_base64(img)

    resp = httpx.post(
        f"{ZHIPU_BASE_URL}/api/paas/v4/chat/completions",
        headers={
            "Authorization": f"Bearer {ZHIPU_API_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "model": "glm-5v-turbo",
            "max_tokens": 1024,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {"url": b64},
                        },
                        {
                            "type": "text",
                            "text": ANALYSIS_PROMPT,
                        },
                    ],
                }
            ],
        },
        timeout=60.0,
    )
    resp.raise_for_status()
    data = resp.json()
    text_content = data["choices"][0]["message"]["content"]
    return _parse_llm_json(text_content)


# ============================================================
# 后端 2：Anthropic Claude
# ============================================================

def _analyze_with_anthropic(img: Image.Image) -> dict:
    """调用 Claude Vision API。"""
    import httpx

    b64 = _image_to_base64(img)

    resp = httpx.post(
        f"{ANTHROPIC_BASE_URL}/v1/messages",
        headers={
            "x-api-key": ANTHROPIC_API_KEY,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": "claude-sonnet-4-20250514",
            "max_tokens": 1024,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": b64,
                            },
                        },
                        {
                            "type": "text",
                            "text": ANALYSIS_PROMPT,
                        },
                    ],
                }
            ],
        },
        timeout=30.0,
    )
    resp.raise_for_status()
    text_content = "".join(
        b["text"]
        for b in resp.json().get("content", [])
        if b.get("type") == "text"
    )
    return _parse_llm_json(text_content)


# ============================================================
# 后端 3：OpenAI GPT-4o
# ============================================================

def _analyze_with_openai(img: Image.Image) -> dict:
    """调用 OpenAI GPT-4o Vision API。"""
    import httpx

    b64 = _image_to_base64(img)

    resp = httpx.post(
        f"{OPENAI_BASE_URL}/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {OPENAI_API_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "model": "gpt-4o",
            "max_tokens": 1024,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/png;base64,{b64}",
                            },
                        },
                        {
                            "type": "text",
                            "text": ANALYSIS_PROMPT,
                        },
                    ],
                }
            ],
        },
        timeout=30.0,
    )
    resp.raise_for_status()
    text_content = resp.json()["choices"][0]["message"]["content"]
    return _parse_llm_json(text_content)


# ============================================================
# 后端 4：Tesseract 本地 OCR（兜底，仅丰田/保时捷）
# ============================================================

_TOYOTA_ORDER = re.compile(r'(?:S|\$)(\d{8,15})')
_TOYOTA_LIST_KW = [
    '结果列表', '序号', '工单号 No', '工单号No', '工单号 No.',
]
_PORSCHE_DMS = re.compile(
    r'SRV[_\s](\d{3,6})[_\s](\d{2})[_\s]([A-Za-z]?\d{3,8})'
)
_PORSCHE_DETAIL_KW = [
    '一般数据', '修理订单号', '人工操作', '零件号', '工作范围', '车辆分析协议',
]
_PORSCHE_LIST_KW = [
    'DMS 订单号', 'DMS订单号', '过滤设置', '保养/检查',
]
_PORSCHE_CONFIG_KW = [
    '车辆设备', 'M编号', 'MNR', '车身规格', '设备细节',
]


def _preprocess(img: Image.Image) -> Image.Image:
    """灰度 + 对比度增强 + 二值化。"""
    gray = ImageOps.grayscale(img)
    contrast = ImageOps.autocontrast(gray, cutoff=5)
    return contrast.point(lambda x: 255 if x > 128 else 0)


def _analyze_with_tesseract(img: Image.Image) -> dict:
    """Tesseract OCR 兜底（仅支持丰田 DMS / 保时捷 PCSS）。"""
    import pytesseract

    text = pytesseract.image_to_string(img, lang='chi_sim+eng')
    try:
        text += '\n' + pytesseract.image_to_string(
            _preprocess(img), lang='chi_sim+eng'
        )
    except Exception:
        pass

    # 判断系统
    porsche = sum(
        1
        for k in [
            'PORSCHE', 'Porsche', 'SRV_', '一般数据',
            '修理订单号', 'ZEUR',
        ]
        if k in text
    )
    toyota = sum(
        1
        for k in [
            '结果列表', '工单号 No', '工单信息', '套餐项目',
            '维修项目', '零件项目',
        ]
        if k in text
    )

    if porsche > toyota:
        # 保时捷
        if sum(1 for k in _PORSCHE_CONFIG_KW if k in text) >= 2:
            return {'type': 'config', 'system': 'porsche', 'order_ids': []}
        srv = _PORSCHE_DMS.findall(text)
        ids = list(dict.fromkeys(
            f"SRV_{m[0]}_{m[1]}_{m[2]}" for m in srv
        ))
        if '一般数据' in text and (
            '修理订单号' in text or '工作范围' in text
        ):
            t = 'detail'
        elif (
            len(srv) >= 3
            or sum(1 for k in _PORSCHE_LIST_KW if k in text) >= 2
        ):
            t = 'list'
        elif sum(1 for k in _PORSCHE_DETAIL_KW if k in text) >= 3:
            t = 'detail'
        else:
            t = 'unknown'
        return {'type': t, 'system': 'porsche', 'order_ids': ids}
    else:
        # 丰田
        sys_name = 'toyota' if toyota >= 1 else 'unknown'
        raw = _TOYOTA_ORDER.findall(text)
        ids = sorted(set('S' + m for m in raw))
        kw = sum(1 for k in _TOYOTA_LIST_KW if k in text)
        if kw >= 1 and len(ids) > 1:
            t = 'list'
        elif ids:
            t = 'detail'
        else:
            t = 'unknown'
        return {'type': t, 'system': sys_name, 'order_ids': ids}


# ============================================================
# 统一入口
# ============================================================

_BACKENDS = [
    ('zhipu',     lambda: ZHIPU_API_KEY,     _analyze_with_zhipu),
    ('anthropic', lambda: ANTHROPIC_API_KEY,  _analyze_with_anthropic),
    ('openai',    lambda: OPENAI_API_KEY,     _analyze_with_openai),
    ('tesseract', lambda: True,               _analyze_with_tesseract),
]


def ocr_image(img: Image.Image, lang: str = 'chi_sim+eng') -> dict:
    """
    分析截图，返回页面类型和工单号。

    自动按优先级选择可用后端：智谱 → Claude → GPT-4o → Tesseract

    Returns:
        {
            "type": "list" | "detail" | "config" | "unknown",
            "system": "系统名称",
            "order_ids": ["订单号1", ...],
        }
    """
    backend = LLM_BACKEND.lower()

    if backend != "auto":
        # 强制指定
        for name, key_fn, fn in _BACKENDS:
            if name == backend:
                try:
                    return fn(img)
                except Exception as e:
                    logger.error("Backend %s failed: %s", name, e)
                    if name != 'tesseract':
                        logger.info("Falling back to tesseract")
                        return _analyze_with_tesseract(img)
                    raise

    # auto：按优先级尝试
    for name, key_fn, fn in _BACKENDS:
        if not key_fn():
            continue
        try:
            result = fn(img)
            logger.info("Used backend: %s", name)
            return result
        except Exception as e:
            logger.warning("Backend %s failed, trying next: %s", name, e)
            continue

    return {'type': 'unknown', 'system': 'unknown', 'order_ids': []}
