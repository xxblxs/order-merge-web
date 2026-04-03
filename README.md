# 工单截图智能拼接工具

将汽车维修工单的列表页截图与详情页截图，根据订单号自动匹配并纵向拼接成长截图。

## 支持的系统

| 模式 | 支持范围 | 需要 |
|------|----------|------|
| **LLM 视觉模式**（推荐） | 任意汽车系统（丰田、保时捷、宝马、奔驰、大众…） | API Key |
| Tesseract 兜底 | 仅丰田 DMS / 保时捷 PCSS | 无需 Key |

## 快速开始

### 方式一：Docker

```bash
# 构建
docker build -t order-merger .

# 启动（设置你的智谱 API Key）
docker run -d -p 8000:8000 -e ZHIPU_API_KEY=你的Key order-merger
```

### 方式二：本地 Python

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. （可选）安装 Tesseract
#    Ubuntu: sudo apt install tesseract-ocr tesseract-ocr-chi-sim
#    macOS:  brew install tesseract

# 3. 设置 API Key
export ZHIPU_API_KEY=你的Key

# 4. 启动
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

打开浏览器访问 **http://localhost:8000**

## 环境变量

| 变量 | 说明 | 默认 |
|------|------|------|
| `ZHIPU_API_KEY` | 智谱 API Key（推荐，便宜） | - |
| `ANTHROPIC_API_KEY` | Claude API Key | - |
| `OPENAI_API_KEY` | OpenAI API Key | - |
| `LLM_BACKEND` | `auto` / `zhipu` / `anthropic` / `openai` / `tesseract` | `auto` |

`auto` 模式优先级：智谱 → Claude → OpenAI → Tesseract

## 使用流程

1. 上传工单截图（列表页 + 详情页混合上传）
2. 系统自动识别类型和订单号
3. 确认或手动修正
4. 点击「开始拼接」下载结果

## 项目结构

```
├── app/
│   ├── main.py              # FastAPI 入口
│   ├── services/
│   │   ├── ocr.py           # OCR 识别（多后端）
│   │   └── merger.py        # 图片拼接
│   └── templates/
│       └── index.html       # Web 前端
├── Dockerfile
├── requirements.txt
└── README.md
```
