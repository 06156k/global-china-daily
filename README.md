# 海外视野 · 每日全球与涉华精读

全自动海外主流媒体与前沿 AI 每日深度早报：每天 **北京时间 07:30** 通过 GitHub Actions 自动抓取 12 家全球主流媒体 + 硅谷 AI 科技媒体，经 DeepSeek API 编译为**免跳外链、手机优先排版**的中文深度精读，部署到 GitHub Pages 并支持 Bark / 飞书一键推送到手机。

- **在线手机版**：https://06156k.github.io/global-china-daily/（支持日间/护眼/OLED深色三主题、三档字号、雷达聚焦、站内搜索与往期抽屉）

## 核心板块
1. **海外主流媒体看中国**：覆盖 Reuters、AP、FT、Bloomberg、NYT、WSJ、BBC、The Economist、Nikkei Asia、SCMP、联合早报、Al Jazeera，支持同题多视角口径对比。
2. **全球重要新闻**：聚焦地缘政治、主要央行与宏观经济、能源贸易与重大国际局势。
3. **AI 与前沿科技动态**：覆盖 Reuters/Bloomberg/FT AI 频道、MIT Technology Review、TechCrunch、The Verge 及海外对中国 AI 生态的关注。

## GitHub 部署与自动推送配置
1. 新建 GitHub 仓库并将本项目代码推送到 `main` 分支。
2. 打开仓库 `Settings -> Pages`，将 **Source** 设为 **GitHub Actions**。
3. 打开仓库 `Settings -> Secrets and variables -> Actions`，添加以下 Secrets：
   - `DEEPSEEK_API_KEY`（必填，用于 AI 深度精读编译）
   - `BARK_URL`（可选，iPhone 推送地址，格式如 `https://api.day.app/你的Key`）
   - `FEISHU_WEBHOOK_URL`（可选，飞书自定义机器人 Webhook 地址）
4. 在 `Actions` 页面点击 `每日海外视野早报自动更新与推送 -> Run workflow` 即可立即生成并发布首期日报。

## 本地运行
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export DEEPSEEK_API_KEY="sk-xxx"
python main.py
```
