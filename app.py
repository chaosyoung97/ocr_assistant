import os
import re
from datetime import datetime
from typing import List, Dict, Optional
from io import BytesIO

from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from PIL import Image
import dashscope
from dateutil import parser as date_parser

app = FastAPI(title="行驶证年检页 OCR 服务")

# 配置 CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 初始化百炼大模型
dashscope.api_key = os.getenv("DASHSCOPE_API_KEY", "")


class OCRResponse(BaseModel):
    """OCR 响应模型"""
    success: bool
    message: str
    all_validity_periods: List[str]  # 所有识别到的检验有效期（完整日期格式）
    full_validity_period: List[str]  # 所有到月份的有效期截止日期（年月格式，如 2024-01）
    latest_validity_period: Optional[str]  # 最新的检验有效期（从 full_validity_period 中取）
    full_text: Optional[str] = None  # 完整的OCR文本


def extract_validity_periods(text: str) -> List[str]:
    """
    从OCR文本中提取所有检验有效期（完整日期格式）
    支持多种日期格式：XXXX年XX月XX日、XXXX-XX-XX、XXXX.XX.XX等
    """
    validity_periods = []
    
    # 匹配各种日期格式（更全面的正则表达式）
    patterns = [
        # 标准格式：检验有效期至：2024年01月01日
        r'检验有效期[至到]?[：:]\s*(\d{4})[年\-\./](\d{1,2})[月\-\./](\d{1,2})[日]?',
        # 简化格式：有效期至：2024年01月01日
        r'有效期[至到]?[：:]\s*(\d{4})[年\-\./](\d{1,2})[月\-\./](\d{1,2})[日]?',
        # 检验记录格式：检验有效期 2024年01月01日
        r'检验有效期\s+(\d{4})[年\-\./](\d{1,2})[月\-\./](\d{1,2})[日]?',
        # 纯日期格式（四位数年份开头，可能在检验相关文本附近）
        r'(\d{4})[年\-\./](\d{1,2})[月\-\./](\d{1,2})[日]?',
    ]
    
    found_dates = set()
    
    for pattern in patterns:
        matches = re.finditer(pattern, text)
        for match in matches:
            try:
                year = match.group(1)
                month = match.group(2).zfill(2)
                day = match.group(3).zfill(2)
                
                # 验证年月日的合理性
                year_int = int(year)
                month_int = int(month)
                day_int = int(day)
                
                # 年份应该在合理范围内（2000-2100）
                if year_int < 2000 or year_int > 2100:
                    continue
                
                # 月份应该在1-12之间
                if month_int < 1 or month_int > 12:
                    continue
                
                # 日期应该在1-31之间（后续会验证具体日期有效性）
                if day_int < 1 or day_int > 31:
                    continue
                
                date_str = f"{year}-{month}-{day}"
                
                # 验证日期有效性（会检查月份天数等）
                try:
                    datetime.strptime(date_str, "%Y-%m-%d")
                    found_dates.add(date_str)
                except ValueError:
                    continue
                    
            except (ValueError, IndexError, AttributeError):
                continue
    
    # 转换为列表并排序
    validity_periods = sorted(list(found_dates))
    
    return validity_periods


def extract_validity_periods_to_month(text: str) -> List[str]:
    """
    从OCR文本中提取所有到月份的有效期截止日期（年月格式，如 2024-01）
    支持多种日期格式：XXXX年XX月、XXXX年XX月XX日等
    """
    validity_periods = []
    
    # 匹配各种日期格式（重点提取年月）
    patterns = [
        # 标准格式：检验有效期至：2024年01月
        r'检验有效期[至到]?[：:]\s*(\d{4})[年\-\./](\d{1,2})[月]',
        # 简化格式：有效期至：2024年01月
        r'有效期[至到]?[：:]\s*(\d{4})[年\-\./](\d{1,2})[月]',
        # 检验记录格式：检验有效期 2024年01月
        r'检验有效期\s+(\d{4})[年\-\./](\d{1,2})[月]',
        # 年月格式：2024年01月
        r'(\d{4})[年\-\./](\d{1,2})[月](?!\d)',  # 确保后面不跟数字（避免匹配到日）
        # 从完整日期中提取年月（如 2024年01月15日 -> 2024-01）
        r'(\d{4})[年\-\./](\d{1,2})[月\-\./](\d{1,2})[日]?',
    ]
    
    found_periods = set()
    
    for pattern in patterns:
        matches = re.finditer(pattern, text)
        for match in matches:
            try:
                year = match.group(1)
                month = match.group(2).zfill(2)
                
                # 验证年月的合理性
                year_int = int(year)
                month_int = int(month)
                
                # 年份应该在合理范围内（2000-2100）
                if year_int < 2000 or year_int > 2100:
                    continue
                
                # 月份应该在1-12之间
                if month_int < 1 or month_int > 12:
                    continue
                
                # 年月格式：YYYY-MM
                period_str = f"{year}-{month}"
                
                # 验证年月有效性
                try:
                    datetime.strptime(period_str + "-01", "%Y-%m-%d")
                    found_periods.add(period_str)
                except ValueError:
                    continue
                    
            except (ValueError, IndexError, AttributeError):
                continue
    
    # 转换为列表并排序
    validity_periods = sorted(list(found_periods))
    
    return validity_periods


def find_latest_validity_period(periods: List[str]) -> Optional[str]:
    """
    找出最新的检验有效期（从年月格式的列表中，如 2024-01）
    """
    if not periods:
        return None
    
    try:
        # 将年月字符串转换为datetime对象（假设为每月的第一天）并排序
        dates = []
        for p in periods:
            try:
                # 尝试解析为 YYYY-MM 格式
                if len(p) == 7 and p.count('-') == 1:
                    year, month = p.split('-')
                    date_obj = datetime.strptime(f"{year}-{month}-01", "%Y-%m-%d")
                    dates.append((date_obj, p))
                # 如果是完整日期格式 YYYY-MM-DD，也支持
                elif len(p) == 10 and p.count('-') == 2:
                    date_obj = datetime.strptime(p, "%Y-%m-%d")
                    # 转换为年月格式
                    period_str = date_obj.strftime("%Y-%m")
                    dates.append((date_obj, period_str))
            except ValueError:
                continue
        
        if not dates:
            return None
        
        # 找出最新的日期
        latest_date, latest_period = max(dates, key=lambda x: x[0])
        return latest_period
    except (ValueError, IndexError) as e:
        return None


async def ocr_with_dashscope(image_bytes: bytes) -> str:
    """
    使用百炼大模型进行OCR识别
    """
    if not dashscope.api_key:
        raise HTTPException(
            status_code=500,
            detail="DASHSCOPE_API_KEY 未配置，请在环境变量中设置"
        )
    
    import base64
    
    try:
        # 使用百炼大模型的多模态对话API（通义千问视觉模型）
        from dashscope import MultiModalConversation
        
        # 将图片转换为base64
        image_base64 = base64.b64encode(image_bytes).decode('utf-8')
        
        # 调用多模态API进行OCR
        messages = [
            {
                "role": "user",
                "content": [
                    {
                        "image": f"data:image/jpeg;base64,{image_base64}"
                    },
                    {
                        "text": "请识别这张行驶证年检页图片中的所有文字内容，特别关注检验有效期信息。请完整输出所有文字，包括所有检验有效期。如果有多条检验记录，请全部列出。"
                    }
                ]
            }
        ]
        
        response = MultiModalConversation.call(
            model='qwen-vl-max',
            messages=messages
        )
        
        if response.status_code == 200:
            # 提取文本内容
            if hasattr(response, 'output') and hasattr(response.output, 'choices'):
                content = response.output.choices[0].message.content
                if isinstance(content, list) and len(content) > 0:
                    if hasattr(content[0], 'text'):
                        return content[0].text
                    elif isinstance(content[0], dict) and 'text' in content[0]:
                        return content[0]['text']
                    else:
                        return str(content[0])
                else:
                    return str(content)
            else:
                return str(response.output)
        else:
            raise HTTPException(
                status_code=500,
                detail=f"OCR识别失败: {getattr(response, 'message', '未知错误')}"
            )
    
    except Exception as e:
        # 如果多模态API失败，尝试使用通义千问视觉模型的其他版本
        try:
            from dashscope import MultiModalConversation
            
            image_base64 = base64.b64encode(image_bytes).decode('utf-8')
            
            messages = [
                {
                    "role": "user",
                    "content": [
                        {
                            "image": f"data:image/jpeg;base64,{image_base64}"
                        },
                        {
                            "text": "请识别这张行驶证年检页图片中的所有文字内容，特别关注检验有效期信息。请完整输出所有文字，包括所有检验有效期。"
                        }
                    ]
                }
            ]
            
            response = MultiModalConversation.call(
                model='qwen-vl-plus',
                messages=messages
            )
            
            if response.status_code == 200:
                if hasattr(response, 'output') and hasattr(response.output, 'choices'):
                    content = response.output.choices[0].message.content
                    if isinstance(content, list) and len(content) > 0:
                        if hasattr(content[0], 'text'):
                            return content[0].text
                        elif isinstance(content[0], dict) and 'text' in content[0]:
                            return content[0]['text']
                        else:
                            return str(content[0])
                    else:
                        return str(content)
                else:
                    return str(response.output)
            else:
                raise HTTPException(
                    status_code=500,
                    detail=f"OCR识别失败: {getattr(response, 'message', '未知错误')}"
                )
        except Exception as e2:
            raise HTTPException(
                status_code=500,
                detail=f"OCR识别失败: {str(e2)}"
            )


@app.post("/api/ocr", response_model=OCRResponse)
async def ocr_vehicle_license(image: UploadFile = File(...)):
    """
    行驶证年检页OCR识别接口
    """
    # 验证文件类型
    if not image.content_type.startswith('image/'):
        raise HTTPException(
            status_code=400,
            detail="请上传图片文件"
        )
    
    try:
        # 读取图片
        image_bytes = await image.read()
        
        # 验证图片
        img = Image.open(BytesIO(image_bytes))
        img.verify()
        
        # 重新打开图片（verify后需要重新打开）
        img = Image.open(BytesIO(image_bytes))
        
        # 转换为RGB格式（如果不是）
        if img.mode != 'RGB':
            img = img.convert('RGB')
        
        # 保存为字节流
        output = BytesIO()
        img.save(output, format='JPEG')
        image_bytes = output.getvalue()
        
        # 调用OCR识别
        ocr_text = await ocr_with_dashscope(image_bytes)
        
        # 提取检验有效期（完整日期格式）
        validity_periods = extract_validity_periods(ocr_text)
        
        # 提取到月份的有效期截止日期（年月格式）
        full_validity_period = extract_validity_periods_to_month(ocr_text)
        
        # 如果完整日期格式中有数据，也提取年月格式
        for period in validity_periods:
            try:
                # 从完整日期中提取年月
                date_obj = datetime.strptime(period, "%Y-%m-%d")
                month_period = date_obj.strftime("%Y-%m")
                full_validity_period.append(month_period)
            except ValueError:
                continue
        
        # 去重并排序
        full_validity_period = sorted(list(set(full_validity_period)))
        
        # 找出最新的检验有效期（从年月格式列表中）
        latest_period = find_latest_validity_period(full_validity_period)
        
        return OCRResponse(
            success=True,
            message="识别成功",
            all_validity_periods=validity_periods,
            full_validity_period=full_validity_period,
            latest_validity_period=latest_period,
            full_text=ocr_text
        )
    
    except Exception as e:
        return OCRResponse(
            success=False,
            message=f"识别失败: {str(e)}",
            all_validity_periods=[],
            full_validity_period=[],
            latest_validity_period=None
        )


@app.get("/", response_class=HTMLResponse)
async def test_page():
    """
    返回测试页面
    """
    return """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>行驶证年检页 OCR 测试</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            padding: 20px;
        }
        
        .container {
            max-width: 1200px;
            margin: 0 auto;
            background: white;
            border-radius: 20px;
            box-shadow: 0 20px 60px rgba(0, 0, 0, 0.3);
            overflow: hidden;
        }
        
        .header {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 30px;
            text-align: center;
        }
        
        .header h1 {
            font-size: 32px;
            margin-bottom: 10px;
        }
        
        .header p {
            opacity: 0.9;
            font-size: 16px;
        }
        
        .content {
            padding: 40px;
            display: flex;
            gap: 30px;
            min-height: calc(100vh - 200px);
        }
        
        .left-panel {
            flex: 0 0 400px;
            display: flex;
            flex-direction: column;
        }
        
        .right-panel {
            flex: 1;
            display: flex;
            flex-direction: column;
            overflow-y: auto;
            max-height: calc(100vh - 200px);
        }
        
        .upload-area {
            border: 3px dashed #667eea;
            border-radius: 15px;
            padding: 40px;
            text-align: center;
            background: #f8f9fa;
            transition: all 0.3s ease;
            cursor: pointer;
            margin-bottom: 20px;
        }
        
        .upload-area:hover {
            background: #e9ecef;
            border-color: #764ba2;
        }
        
        .upload-area.dragover {
            background: #e7f3ff;
            border-color: #667eea;
        }
        
        .upload-icon {
            font-size: 48px;
            margin-bottom: 20px;
        }
        
        .upload-text {
            font-size: 18px;
            color: #495057;
            margin-bottom: 10px;
        }
        
        .upload-hint {
            font-size: 14px;
            color: #6c757d;
        }
        
        #fileInput {
            display: none;
        }
        
        .btn {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            border: none;
            padding: 15px 40px;
            font-size: 16px;
            border-radius: 25px;
            cursor: pointer;
            transition: all 0.3s ease;
            margin-top: 20px;
        }
        
        .btn:hover {
            transform: translateY(-2px);
            box-shadow: 0 5px 15px rgba(102, 126, 234, 0.4);
        }
        
        .btn:disabled {
            opacity: 0.6;
            cursor: not-allowed;
            transform: none;
        }
        
        .preview-area {
            display: none;
            flex: 1;
            background: #f8f9fa;
            border-radius: 15px;
            padding: 20px;
            overflow: hidden;
        }
        
        .preview-area.active {
            display: flex;
            flex-direction: column;
        }
        
        .preview-area h3 {
            margin-bottom: 15px;
            color: #495057;
            font-size: 18px;
        }
        
        .preview-image {
            max-width: 100%;
            border-radius: 10px;
            box-shadow: 0 4px 15px rgba(0, 0, 0, 0.1);
            object-fit: contain;
            flex: 1;
            max-height: calc(100vh - 400px);
        }
        
        .result-area {
            display: none;
        }
        
        .result-area.active {
            display: block;
        }
        
        @media (max-width: 1024px) {
            .content {
                flex-direction: column;
            }
            
            .left-panel {
                flex: 1;
            }
            
            .right-panel {
                max-height: none;
            }
        }
        
        .result-card {
            background: #f8f9fa;
            border-radius: 10px;
            padding: 20px;
            margin-bottom: 20px;
            transition: transform 0.2s ease, box-shadow 0.2s ease;
        }
        
        .result-card:hover {
            transform: translateY(-2px);
            box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
        }
        
        .result-card.highlight {
            background: linear-gradient(135deg, #e7f3ff 0%, #f0f8ff 100%);
            border: 2px solid #667eea;
        }
        
        .result-title {
            font-size: 18px;
            font-weight: bold;
            color: #495057;
            margin-bottom: 15px;
            display: flex;
            align-items: center;
        }
        
        .result-title::before {
            content: "✓";
            background: #28a745;
            color: white;
            width: 24px;
            height: 24px;
            border-radius: 50%;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            margin-right: 10px;
            font-size: 14px;
        }
        
        .validity-list {
            list-style: none;
            padding: 0;
        }
        
        .validity-item {
            background: white;
            padding: 15px;
            border-radius: 8px;
            margin-bottom: 10px;
            border-left: 4px solid #667eea;
        }
        
        .validity-item.latest {
            border-left-color: #28a745;
            background: #d4edda;
        }
        
        .validity-item.latest::after {
            content: " (最新)";
            color: #28a745;
            font-weight: bold;
        }
        
        .full-text {
            background: white;
            padding: 20px;
            border-radius: 8px;
            white-space: pre-wrap;
            font-family: 'Courier New', monospace;
            font-size: 14px;
            line-height: 1.6;
            max-height: 400px;
            overflow-y: auto;
        }
        
        .loading {
            display: none;
            text-align: center;
            padding: 20px;
            position: fixed;
            top: 50%;
            left: 50%;
            transform: translate(-50%, -50%);
            background: white;
            border-radius: 15px;
            box-shadow: 0 10px 40px rgba(0, 0, 0, 0.3);
            z-index: 1000;
            min-width: 200px;
        }
        
        .loading.active {
            display: block;
        }
        
        .spinner {
            border: 4px solid #f3f3f3;
            border-top: 4px solid #667eea;
            border-radius: 50%;
            width: 40px;
            height: 40px;
            animation: spin 1s linear infinite;
            margin: 0 auto 20px;
        }
        
        @keyframes spin {
            0% { transform: rotate(0deg); }
            100% { transform: rotate(360deg); }
        }
        
        .error {
            background: #f8d7da;
            color: #721c24;
            padding: 15px;
            border-radius: 8px;
            margin-top: 20px;
            border-left: 4px solid #dc3545;
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🚗 行驶证年检页 OCR 识别</h1>
            <p>上传行驶证年检页图片，自动识别所有检验有效期并找出最新的</p>
        </div>
        
        <div class="content">
            <div class="left-panel">
                <div class="upload-area" id="uploadArea">
                    <div class="upload-icon">📷</div>
                    <div class="upload-text">点击或拖拽图片到此处上传</div>
                    <div class="upload-hint">支持 JPG、PNG 等常见图片格式</div>
                    <input type="file" id="fileInput" accept="image/*">
                </div>
                
                <div class="preview-area" id="previewArea">
                    <h3>预览图片</h3>
                    <img id="previewImage" class="preview-image" alt="预览图片">
                </div>
            </div>
            
            <div class="right-panel">
                <div class="result-area" id="resultArea">
                    <div class="result-card highlight" id="latestCard">
                        <div class="result-title">🎯 最新检验有效期</div>
                        <div id="latestValidity" style="font-size: 24px; color: #28a745; font-weight: bold; padding: 20px; background: white; border-radius: 8px; text-align: center; margin-top: 10px;"></div>
                    </div>
                    
                    <div class="result-card">
                        <div class="result-title">📅 所有到月份的有效期截止日期</div>
                        <ul class="validity-list" id="fullValidityList"></ul>
                    </div>
                    
                    <div class="result-card">
                        <div class="result-title">📋 所有检验有效期（完整日期）</div>
                        <ul class="validity-list" id="validityList"></ul>
                    </div>
                    
                    <div class="result-card">
                        <div class="result-title">📄 完整识别文本</div>
                        <div class="full-text" id="fullText"></div>
                    </div>
                </div>
                
                <div id="errorArea"></div>
            </div>
            
            <div class="loading" id="loading">
                <div class="spinner"></div>
                <p>正在识别中，请稍候...</p>
            </div>
        </div>
    </div>
    
    <script>
        const uploadArea = document.getElementById('uploadArea');
        const fileInput = document.getElementById('fileInput');
        const previewArea = document.getElementById('previewArea');
        const previewImage = document.getElementById('previewImage');
        const resultArea = document.getElementById('resultArea');
        const loading = document.getElementById('loading');
        const validityList = document.getElementById('validityList');
        const fullValidityList = document.getElementById('fullValidityList');
        const latestValidity = document.getElementById('latestValidity');
        const fullText = document.getElementById('fullText');
        const errorArea = document.getElementById('errorArea');
        
        // 点击上传区域
        uploadArea.addEventListener('click', () => {
            fileInput.click();
        });
        
        // 拖拽上传
        uploadArea.addEventListener('dragover', (e) => {
            e.preventDefault();
            uploadArea.classList.add('dragover');
        });
        
        uploadArea.addEventListener('dragleave', () => {
            uploadArea.classList.remove('dragover');
        });
        
        uploadArea.addEventListener('drop', (e) => {
            e.preventDefault();
            uploadArea.classList.remove('dragover');
            const files = e.dataTransfer.files;
            if (files.length > 0) {
                handleFile(files[0]);
            }
        });
        
        // 文件选择
        fileInput.addEventListener('change', (e) => {
            if (e.target.files.length > 0) {
                handleFile(e.target.files[0]);
            }
        });
        
        function handleFile(file) {
            if (!file.type.startsWith('image/')) {
                showError('请选择图片文件！');
                return;
            }
            
            // 显示预览
            const reader = new FileReader();
            reader.onload = (e) => {
                previewImage.src = e.target.result;
                previewArea.classList.add('active');
                resultArea.classList.remove('active');
                errorArea.innerHTML = '';
            };
            reader.readAsDataURL(file);
            
            // 上传并识别
            uploadAndRecognize(file);
        }
        
        async function uploadAndRecognize(file) {
            const formData = new FormData();
            formData.append('image', file);
            
            loading.classList.add('active');
            resultArea.classList.remove('active');
            errorArea.innerHTML = '';
            
            try {
                const response = await fetch('/api/ocr', {
                    method: 'POST',
                    body: formData
                });
                
                const data = await response.json();
                
                loading.classList.remove('active');
                
                // 调试信息（可选，正式环境可以移除）
                console.log('OCR识别结果:', data);
                console.log('all_validity_periods:', data.all_validity_periods);
                console.log('full_validity_period:', data.full_validity_period);
                
                if (data.success) {
                    displayResults(data);
                } else {
                    showError('识别失败：' + data.message);
                }
            } catch (error) {
                loading.classList.remove('active');
                showError('请求失败：' + error.message);
            }
        }
        
        function displayResults(data) {
            // 显示所有有效期（完整日期格式）
            validityList.innerHTML = '';
            // 检查 all_validity_periods 字段是否存在且有值
            if (data.all_validity_periods !== undefined && Array.isArray(data.all_validity_periods) && data.all_validity_periods.length > 0) {
                // 有完整日期格式，显示完整日期
                data.all_validity_periods.forEach(period => {
                    const li = document.createElement('li');
                    li.className = 'validity-item';
                    li.textContent = period;
                    validityList.appendChild(li);
                });
            } else if (data.full_validity_period !== undefined && Array.isArray(data.full_validity_period) && data.full_validity_period.length > 0) {
                // 如果没有完整日期格式，但有年月格式，则显示年月格式
                data.full_validity_period.forEach(period => {
                    const li = document.createElement('li');
                    li.className = 'validity-item';
                    li.textContent = period + ' (年月格式)';
                    validityList.appendChild(li);
                });
            } else {
                // 都没有识别到
                const li = document.createElement('li');
                li.textContent = '未识别到检验有效期';
                li.style.color = '#6c757d';
                li.style.fontStyle = 'italic';
                validityList.appendChild(li);
            }
            
            // 显示所有到月份的有效期截止日期
            fullValidityList.innerHTML = '';
            if (data.full_validity_period && data.full_validity_period.length > 0) {
                data.full_validity_period.forEach(period => {
                    const li = document.createElement('li');
                    li.className = 'validity-item';
                    if (period === data.latest_validity_period) {
                        li.classList.add('latest');
                    }
                    li.textContent = period;
                    fullValidityList.appendChild(li);
                });
            } else {
                const li = document.createElement('li');
                li.textContent = '未识别到年月格式的有效期';
                fullValidityList.appendChild(li);
            }
            
            // 显示最新有效期（从年月格式中取）
            if (data.latest_validity_period) {
                latestValidity.textContent = data.latest_validity_period;
            } else {
                latestValidity.textContent = '未识别到最新有效期';
            }
            
            // 显示完整文本
            if (data.full_text) {
                fullText.textContent = data.full_text;
            } else {
                fullText.textContent = '无识别文本';
            }
            
            resultArea.classList.add('active');
        }
        
        function showError(message) {
            errorArea.innerHTML = `<div class="error">${message}</div>`;
        }
    </script>
</body>
</html>
"""
