# ⚖️ Malaysia Labor Law AI Assistant

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://malaysia-labor-law-ai-hcauzqstsn3ggyr87ffn9n.streamlit.app/)
![Languages](https://img.shields.io/badge/Languages-EN%20%7C%20%E4%B8%AD%E6%96%87%20%7C%20BM-6366f1)
![Legislation](https://img.shields.io/badge/Malaysian%20Acts-8%20Principal%20%2B%205%20Amendments-10b981)
![Powered by Gemini](https://img.shields.io/badge/Powered%20by-Gemini%20File%20Search-4285F4)

**[English](#english) | [中文说明](#中文说明)**

---

<a id="english"></a>

## Overview

An AI-powered Q&A assistant for Malaysian federal labor and social security legislation, built with **Google Gemini File Search** and **Streamlit**.

- **Live App:** https://malaysia-labor-law-ai-hcauzqstsn3ggyr87ffn9n.streamlit.app/
- **Languages:** English (default), 中文 (Chinese), Bahasa Melayu
- **Legislation Coverage (up to December 2026):**
  - **Principal Acts:**
    - `Act 265` — Employment Act 1955 *(Updated 2023)*
    - `Act 177` — Industrial Relations Act 1967 *(Updated 2021)*
    - `Act 732` — National Wages Consultative Council Act 2011 *(Updated 2015)*
    - `Act 452` — Employees Provident Fund Act 1991 *(Updated 2025)*
    - `Act 4` — Employees' Social Security Act 1969 / SOCSO *(Updated 2024)*
    - `Act 800` — Employment Insurance System Act 2017 / EIS *(Updated 2022)*
    - `Act 514` — Occupational Safety and Health Act 1994 / OSHA *(Reprint 2006)*
    - `Act 753` — Minimum Retirement Age Act 2012 *(Updated 2016)*
  - **Subsequent Un-incorporated Amendment Acts (2022–2026):**
    - `Act A1648` — Occupational Safety and Health (Amendment) Act 2022 *(effective 1 June 2024)*
    - `Act A1748` — National Wages Consultative Council (Amendment) Act 2025 *(effective 1 August 2025)*
    - `Act A1788` — Employees' Social Security (Amendment) Act 2026
    - `Act A1725` — Employment Insurance System (Amendment) Act 2024
    - `Act A1796` — Employment Insurance System (Amendment) Act 2026

## Key Features

- **Frosted-Glass Verification Modal:** Lightweight anti-bot math verification on entry before starting chat.
- **Browser Local History:** Automatically saves recent chat history in `localStorage` so users can refresh and continue chatting (with one-click Clear).
- **Rate-Limit & Quota Protection:**
  - 15 questions per IP/device per 24 hours (displayed live in UI)
  - 10-second cooldown & 500-character input limit
  - Global RPM/RPD safeguards & automatic multi-model fallback (`gemini-3.5-flash-lite` → `gemini-2.5-flash-lite` → `gemini-2.5-flash`)
- **Statutory Citations:** Cites exact Act & Section numbers and points to official Malaysian government portals (`https://lom.agc.gov.my`).

## Deployment (Streamlit Community Cloud)

1. Obtain a free API key from [Google AI Studio](https://aistudio.google.com/).
2. Index the cleaned legislation Markdown files once using `build_index.py` to obtain `FILE_SEARCH_STORE_NAME`.
3. Deploy `app.py` on [Streamlit Community Cloud](https://share.streamlit.io/) and add to **Secrets**:
   ```toml
   GEMINI_API_KEY = "your_api_key"
   FILE_SEARCH_STORE_NAME = "fileSearchStores/your_store_id"
   ```

> **Disclaimer:** For statutory reference and informational purposes only. This does not constitute formal legal advice. Please consult a qualified Malaysian lawyer or JTKSM for specific disputes.

---

<a id="中文说明"></a>

## 中文说明

基于 **Google Gemini File Search** 与 **Streamlit** 构建的马来西亚劳工法令 AI 问答助手，收录截至 **2026 年 12 月前** 的 8 部核心联邦劳工/社保主法令及 5 部最新修订法案。

- **在线访问：** https://malaysia-labor-law-ai-hcauzqstsn3ggyr87ffn9n.streamlit.app/
- **支持语言：** 英文（默认）、中文、马来语（Bahasa Melayu）
- **收录法令范围：**
  - **8 部主法令：** 雇佣法 (`Act 265`)、劳资关系法 (`Act 177`)、国家薪金协商理事会法 (`Act 732`)、公积金法 EPF (`Act 452`)、社险法 SOCSO (`Act 4`)、就业保险法 EIS (`Act 800`)、职业安全与健康法 OSHA (`Act 514`)、最低退休年龄法 (`Act 753`)。
  - **5 部未合并修订案（2022–2026）：** `Act A1648` (OSHA 2022/2024 大修)、`Act A1748` (NWCCA 2025)、`Act A1788` (SOCSO 2026)、`Act A1725` & `Act A1796` (EIS 2024/2026)。

### 核心功能

- **磨砂透明人机验证弹窗：** 首次进入需完成轻量算术验证方可开始对话，防止脚本刷屏。
- **浏览器本地聊天记录：** 自动将近期对话保存在用户浏览器 `localStorage` 中，刷新后可继续聊天，并支持右上角一键彻底清空。
- **防刷限流与多模型自动降级：** 单 IP / 设备 24 小时限制 15 次提问（界面实时显示剩余次数）、10 秒冷却、500 字输入限制，以及多模型自动降级切换。
- **法条溯源：** 回答注明具体法令与条文号，并附上马来西亚总检察署联邦法律门户等官方查询网址（`https://lom.agc.gov.my`）。

### 部署方式（0 元上线）

1. 在 [Google AI Studio](https://aistudio.google.com/) 申请免费的 `GEMINI_API_KEY`。
2. 运行 `build_index.py` 建立 File Search 索引库并获取 `FILE_SEARCH_STORE_NAME`。
3. 在 [Streamlit Community Cloud](https://share.streamlit.io/) 部署本仓库的 `app.py`，并在 **Secrets** 中配置 `GEMINI_API_KEY` 与 `FILE_SEARCH_STORE_NAME` 即可公开访问。

> **免责声明：** 本工具仅供法律条文检索与学习参考，不构成正式法律意见。具体劳资争议或合规决策，请咨询马来西亚执业律师或劳工局（JTKSM）。
