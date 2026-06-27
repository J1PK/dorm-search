# 🏠 院校宿舍查询系统

为高考生提供全国院校宿舍环境真实查询服务，集成宿舍照片、地理位置、AI 智能分析，帮你提前了解未来四年的生活环境。

## 功能特色

- 🔍 **智能检索** — 输入院校名称即可搜索真实宿舍环境信息
- 📸 **宿舍照片** — 自动抓取并过滤相关宿舍图片，排除无关噪声
- 📍 **地理位置** — 基于 Leaflet 地图展示院校位置及周边环境
- 🤖 **AI 分析** — 接入 Claude 大模型，智能分析宿舍环境优劣
- 📱 **移动端适配** — 支持手机端查询，随时随地了解宿舍信息

## 技术栈

| 层级 | 技术 |
|------|------|
| 后端 | Python、Flask |
| 前端 | HTML、CSS、JavaScript、Leaflet |
| AI | Anthropic Claude |
| 搜索 | DuckDuckGo、BeautifulSoup |
| 部署 | 内网穿透（natapp） |

## 快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 配置环境变量
cp .env.example .env
# 编辑 .env，填入 ANTHROPIC_API_KEY

# 3. 启动服务
python app.py
```

访问 http://localhost:5000 即可使用。

## 项目结构

```
├── app.py              # Flask 主应用（路由、搜索、AI分析）
├── data_loader.py      # 数据加载模块（配置与逻辑分离）
├── universities.json   # 全国院校基础数据
├── requirements.txt    # Python 依赖
├── .env.example        # 环境变量模板
├── data/
│   ├── demo.json       # Demo 展示数据
│   ├── filters.json    # 图片/校名过滤规则
│   └── search.json     # 搜索引擎配置
├── static/
│   ├── css/style.css   # 前端样式
│   ├── js/app.js       # 前端交互逻辑
│   └── img/            # 图片资源
├── templates/
│   ├── index.html      # PC端页面
│   └── dorm-mobile.html # 移动端页面
```

## License

MIT
