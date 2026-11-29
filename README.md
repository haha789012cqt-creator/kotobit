# Kotobit

**Kotobit**（言葉 + Bit）是一款轻量化的**英语 / 日语双语词汇与语境训练 Web 应用**，单容器 Docker 部署即可运行在 2C2G 云服务器（常驻内存 < 150 MB）。

## 核心特性
- **点击即发声（Edge TTS + 磁盘缓存）**：点击单词、例句或句子中的任意词元即可发音；支持英/日多音色、`0.75x / 1.0x / 1.25x` 变速、单句循环与盲听遮罩。
- **英日差异化体验**：日语离线分词与假名注音（`fugashi + unidic-lite`）一键开关、东京式声调与语体标签；英语 IPA 音标与实用短语搭配。
- **FSRS-5 间隔复习**：内置标准 FSRS-5 记忆曲线调度、快捷键操作（`Space` 翻面、`1-4` 评分）及学习统计。
- **AI 双语工作台**：文本小翻译、剪贴板粘贴截图翻译（多模态 OCR + 翻译）、表达纠错润色、基于生词生成阅读微短文，且均支持**一键收藏生词进入复习队列**。
- **可扩展的影视/动漫词库架构**：标准 `kotobit-pack-v1` 内容包导入导出（`.json` / `.zip`），并附带本地切片打包脚本 [tools/clip_pack_builder.py](./tools/clip_pack_builder.py)，后续随时批量扩展动漫/美剧原声截图词库。

## 本地开发
```bash
cp .env.example .env
# 在 .env 中填入你的 LLM_BASE_URL 与 LLM_API_KEY

# 后端（Python 3.12）
pip install -r backend/requirements.txt
uvicorn app.main:app --app-dir backend --reload --port 8000

# 前端（另一个终端）
cd frontend && npm install && npm run dev
```

## Docker 单容器部署（80 端口）
```bash
cp .env.example .env
# 编辑 .env 填入真实 LLM_API_KEY
docker compose up -d --build
```

跨平台（如 Mac Apple Silicon 构建 `linux/amd64` 并部署到云服务器）：
```bash
chmod +x scripts/deploy.sh
./scripts/deploy.sh
```

## 制作影视/动漫原声词库扩展包
```bash
python3 tools/clip_pack_builder.py --help
```

详细架构、数据模型与 API 契约见 [ARCHITECTURE.md](./ARCHITECTURE.md)。
