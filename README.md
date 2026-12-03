# 马来西亚劳工法令 AI 问答助手（零成本部署版）

基于 **Google Gemini File Search + Streamlit Community Cloud** 构建，收录截至 2026 年 12 月前的 8 部马来西亚核心劳工法令及 5 部未合并修订案（已清洗为结构化 Markdown）。

## 快速上线步骤（0 元）

### 1. 获取 Google AI Studio API Key
前往 [Google AI Studio](https://aistudio.google.com/) 创建一个免费的 `GEMINI_API_KEY`。

### 2. 本地上传并建立 File Search 索引库
安装依赖并运行索引脚本（只需运行一次）：

```bash
pip install -r requirements.txt
set GEMINI_API_KEY=你的API_KEY
python build_index.py
```

脚本运行完成后，终端会输出一行：
```text
FILE_SEARCH_STORE_NAME = "fileSearchStores/xxxxxxxxxxxx"
```
请复制保存这个 `fileSearchStores/...` 编号。

### 3. 本地测试运行（可选）
在项目目录创建 `.streamlit/secrets.toml`：
```toml
GEMINI_API_KEY = "你的API_KEY"
FILE_SEARCH_STORE_NAME = "fileSearchStores/xxxxxxxxxxxx"
```
然后运行：
```bash
streamlit run app.py
```

### 4. 免费部署到 Streamlit Community Cloud
1. 将本目录代码推送到你的 GitHub 仓库（`.gitignore` 已自动排除 `*.pdf` 和 `.streamlit/secrets.toml`，不会泄露密钥）。
2. 打开 [Streamlit Community Cloud](https://share.streamlit.io/)，用 GitHub 登录并点击 **New app**。
3. 选中你的仓库，Main file path 填 `app.py`。
4. 点开 **Advanced settings -> Secrets**，填入：
   ```toml
   GEMINI_API_KEY = "你的API_KEY"
   FILE_SEARCH_STORE_NAME = "fileSearchStores/xxxxxxxxxxxx"
   ```
5. 点击 **Deploy**，约 1 分钟后即可获得公开访问链接（外部用户无需登录 Google 账号即可直接提问）。
