# 行驶证年检页 OCR 识别服务

基于阿里云百炼大模型（通义千问）的行驶证年检页 OCR 识别服务，能够准确识别年检页中的多个检验有效期，并自动找出最新的检验有效期。

## 功能特点

- ✅ 使用百炼大模型（通义千问视觉模型）进行高精度 OCR 识别
- ✅ 自动识别年检页中的多个检验有效期
- ✅ 智能识别并标记最新的检验有效期
- ✅ 提供完整的识别文本输出
- ✅ 美观的 Web 测试界面
- ✅ 支持拖拽上传图片

## 安装步骤

1. **安装依赖**

```bash
pip install -r requirements.txt
```

2. **配置 API Key**

设置环境变量 `DASHSCOPE_API_KEY`，值为你在阿里云百炼平台获取的 API Key：

```bash
export DASHSCOPE_API_KEY=your_api_key_here
```

或者在 Windows 上：

```cmd
set DASHSCOPE_API_KEY=your_api_key_here
```

3. **启动服务**

```bash
uvicorn app:app --reload --host 0.0.0.0 --port 8000
```

4. **访问测试页面**

在浏览器中打开：`http://localhost:8000`

## API 接口

### POST /api/ocr

上传行驶证年检页图片进行 OCR 识别。

**请求参数：**
- `image`: 图片文件（multipart/form-data）

**响应示例：**

```json
{
  "success": true,
  "message": "识别成功",
  "all_validity_periods": [
    "2023-01-15",
    "2024-01-15",
    "2025-01-15"
  ],
  "latest_validity_period": "2025-01-15",
  "full_text": "完整的OCR识别文本..."
}
```

## 使用说明

1. 打开测试页面
2. 点击上传区域或直接拖拽图片到上传区域
3. 等待识别完成
4. 查看识别结果：
   - 所有检验有效期列表
   - 最新的检验有效期（高亮显示）
   - 完整的识别文本

## 技术栈

- **后端框架**: FastAPI
- **OCR引擎**: 阿里云百炼大模型（通义千问视觉模型）
- **前端**: HTML + CSS + JavaScript
- **图像处理**: Pillow

## 注意事项

1. 确保已正确配置 `DASHSCOPE_API_KEY` 环境变量
2. 支持的图片格式：JPG、PNG 等常见图片格式
3. 建议使用清晰的行驶证年检页图片以获得最佳识别效果
4. 识别结果会显示所有找到的检验有效期，并自动标记最新的

## License

MIT

