"""
Malaysian Labor Law AI Assistant (Streamlit + Gemini File Search)
Covers 8 Principal Acts + 5 un-incorporated Amendment Acts up to December 2026.
Features:
- English (default), Chinese (中文), and Malay (Bahasa Melayu) UI & Q&A
- Non-dismissible frosted-glass verification modal on entry
- Browser localStorage chat history persistence (continue chatting after refresh)
- Per-IP 24h limit (15 questions), global RPM/RPD protection, and auto model fallback
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
import random
import threading
import time
import streamlit as st
import streamlit.components.v1 as components
from google import genai
from google.genai import types
from streamlit_local_storage import LocalStorage

# --- Configuration ---
DEFAULT_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash",
]
REQUEST_TIMEOUT_MS = 25_000
COOLDOWN_SECONDS = 10
MAX_QUESTIONS_PER_SESSION = 15
PER_CLIENT_MAX_24H = 15
PER_CLIENT_WINDOW_SECONDS = 86400
MAX_INPUT_CHARS = 500
GLOBAL_MAX_RPM = 10
GLOBAL_MAX_RPD = 400
MYT = timezone(timedelta(hours=8))
LOCAL_STORAGE_KEY = "my_labor_law_chat_v1"
MAX_STORED_MESSAGES = 30

SYSTEM_INSTRUCTION = """You are a specialized Malaysian Labor Law AI Assistant. You answer questions strictly based on the Malaysian federal legislation indexed in the File Search store (covering 8 Principal Acts and 5 subsequent Amendment Acts up to December 2026):
1. Employment Act 1955 (Act 265) — updated as at 1 Aug 2023
2. Industrial Relations Act 1967 (Act 177) — updated as at 1 Nov 2021
3. National Wages Consultative Council Act 2011 (Act 732) — MUST cross-check Amendment Act A1748 (2025)
4. Employees Provident Fund Act 1991 (Act 452) — updated as at 1 Oct 2025
5. Employees' Social Security Act 1969 (Act 4, SOCSO) — MUST cross-check Amendment Act A1788 (2026)
6. Employment Insurance System Act 2017 (Act 800, EIS) — MUST cross-check Amendment Acts A1725 (2024) and A1796 (2026)
7. Occupational Safety and Health Act 1994 (Act 514, OSHA) — CRITICAL: MUST cross-check Amendment Act A1648 (2022, effective 1 Jun 2024)
8. Minimum Retirement Age Act 2012 (Act 753) — updated as at 1 Nov 2016

Mandatory Rules:
1. **Cite Exact Provisions & Official Source**: Every legal conclusion must cite the exact Act name, Act number, and Section/Schedule (e.g., `Section 60A(1), Employment Act 1955 [Act 265]`). At the end of every answer, include a concise **Source / Where to Find** section stating which Act(s) the answer is based on and where to read the official legislation (e.g., Attorney General's Chambers Federal Legislation Portal `https://lom.agc.gov.my`, and when applicable the relevant agency portal such as JTKSM `https://jtksm.mohr.gov.my`, KWSP `https://www.kwsp.gov.my`, PERKESO `https://www.perkeso.gov.my`, or DOSH `https://www.dosh.gov.my`).
2. **Amendment Cross-Check**: Whenever answering about Act 732, Act 4, Act 800, or Act 514, explicitly check `00_Amendments_Summary.md` and the corresponding `Act A...` amendment files. Never present superseded penalties, thresholds, or definitions as current law without noting the amendment.
3. **No Fabrication**: If the retrieved documents do not contain the answer (e.g., Sabah/Sarawak Labour Ordinances, specific Minimum Wages Order P.U.(A) gazettes not in the store, or case law), clearly state that it is not covered in the indexed Acts.
4. **Language**: Respond in the same language as the user's question (English, Chinese, or Bahasa Melayu), while keeping exact statutory terms/section numbers in English for legal precision.
5. **Clarity**: Structure answers with clear bullet points, applicable conditions, and exceptions. Do NOT mention internal filenames like `.md` or `00_Amendments_Summary.md` in your answer.
"""

UI_TEXT: dict[str, dict] = {
    "English": {
        "page_title": "Malaysia Labor Law AI Assistant",
        "title": "⚖️ Malaysia Labor Law AI Assistant",
        "caption": "Official Malaysian Federal Legislation (8 Principal Acts + 5 Amendment Acts up to Dec 2026)",
        "intro_desc": "AI-powered Q&A assistant covering 8 core Malaysian labor & social security laws (Employment Act 1955, Industrial Relations Act 1967, EPF, SOCSO, EIS, OSHA, Minimum Wages & Minimum Retirement Age) with 2022–2026 amendments.",
        "sidebar_scope_header": "📚 Covered Legislation",
        "sidebar_scope_body": """
**Principal Acts:**
- Act 265: Employment Act 1955 *(2023)*
- Act 177: Industrial Relations Act 1967 *(2021)*
- Act 732: National Wages Consultative Council Act 2011 *(2015)*
- Act 452: EPF Act 1991 *(2025)*
- Act 4: SOCSO Act 1969 *(2024)*
- Act 800: EIS Act 2017 *(2022)*
- Act 514: OSHA 1994 *(2006)*
- Act 753: Minimum Retirement Age Act 2012 *(2016)*

**Linked Amendment Acts (2022–2026):**
- Act A1648 (OSHA 2022/2024 overhaul)
- Act A1748 (NWCCA 2025)
- Act A1788 (SOCSO 2026)
- Act A1725 & A1796 (EIS 2024/2026)
""",
        "disclaimer": "**Disclaimer**: For statutory reference and informational purposes only. This does not constitute formal legal advice. Please consult a qualified Malaysian lawyer or JTKSM for specific disputes.",
        "clear_btn": "🗑️ Clear",
        "quota_pill": "24h Quota: {rem} / {limit}",
        "saved_hint": "💾 Chat history is saved locally in your browser",
        "missing_config": "Missing `GEMINI_API_KEY` or `FILE_SEARCH_STORE_NAME`. Please configure them in Streamlit Secrets or environment variables.",
        "sample_header": "#### 💡 Quick Questions",
        "samples": [
            "How is overtime pay calculated under the Employment Act 1955, and who is eligible?",
            "What are the increased maximum penalties for employers under the OSHA 2022 Amendment (Act A1648)?",
            "Within how many days must an employee file an unfair dismissal representation under the Industrial Relations Act 1967?",
            "What is the statutory minimum retirement age in Malaysia and what are the exceptions?",
        ],
        "sources_label": "📖 Referenced Legislation Files",
        "chat_placeholder": "Ask a question about Malaysian labor laws...",
        "spinner_text": "Searching relevant statutory provisions and amendments...",
        "empty_answer": "No response was generated. Please try rephrasing your question.",
        "limit_reached": f"Session question limit ({MAX_QUESTIONS_PER_SESSION}) reached. Please refresh the page to continue.",
        "cooldown_msg": "Please wait {wait}s before asking another question.",
        "too_long": f"Question is too long (max {MAX_INPUT_CHARS} characters). Please shorten it.",
        "global_rpm": "Too many users asking at the moment. Please retry in {wait}s.",
        "global_rpd": "Daily service quota has been reached. Please try again tomorrow.",
        "client_limit_reached": f"Your IP/device has reached the 24-hour limit ({PER_CLIENT_MAX_24H} questions). Please try again later.",
        "quota_badge": "📊 24h Quota: **{rem} / {limit}** left",
        "captcha_title": "🔒 Verification",
        "captcha_prompt": "Please complete this quick verification before starting the chat.\n\nSolve: **{a} + {b} = ?**",
        "captcha_placeholder": "Enter the answer",
        "captcha_btn": "Verify & Enter Chat",
        "captcha_err": "Incorrect answer. Please try again.",
        "contact": "💬 **Contact / Feedback**: [GitHub (@WilChew)](https://github.com/WilChew) · [Submit Issue](https://github.com/WilChew/malaysia-labor-law-ai/issues)",
        "error_prefix": "Request failed: ",
    },
    "中文": {
        "page_title": "马来西亚劳工法令 AI 助手",
        "title": "⚖️ 马来西亚劳工法令 AI 助手",
        "caption": "基于马来西亚联邦法律官方文本（8 部主法令 + 5 部至 2026 年 12 月前修订案）",
        "intro_desc": "本网页为马来西亚劳工法令 AI 问答助手，收录 8 部核心劳工与社保法令（雇佣法、劳资关系法、EPF、SOCSO、EIS、OSHA、最低薪金理事会法、最低退休年龄法）及 2022–2026 年最新修订案，支持中/英/马来语提问与法条溯源。",
        "sidebar_scope_header": "📚 收录法令范围",
        "sidebar_scope_body": """
**主法令 (Principal Acts):**
- Act 265: Employment Act 1955 *(2023)*
- Act 177: Industrial Relations Act 1967 *(2021)*
- Act 732: National Wages Consultative Council Act 2011 *(2015)*
- Act 452: EPF Act 1991 *(2025)*
- Act 4: SOCSO Act 1969 *(2024)*
- Act 800: EIS Act 2017 *(2022)*
- Act 514: OSHA 1994 *(2006)*
- Act 753: Minimum Retirement Age Act 2012 *(2016)*

**已关联最新修订案 (2022–2026):**
- Act A1648 (OSHA 2022/2024 大修)
- Act A1748 (NWCCA 2025)
- Act A1788 (SOCSO 2026)
- Act A1725 & A1796 (EIS 2024/2026)
""",
        "disclaimer": "**免责声明**：本工具仅供法律条文检索与学习参考，不构成正式法律意见。具体劳资争议或合规决策，请咨询马来西亚执业律师或劳工局（JTKSM）。",
        "clear_btn": "🗑️ 清空对话",
        "quota_pill": "24h 剩余: {rem} / {limit}",
        "saved_hint": "💾 聊天记录已自动保存在您的浏览器本地，刷新可继续对话",
        "missing_config": "尚未配置 `GEMINI_API_KEY` 或 `FILE_SEARCH_STORE_NAME`。请在 Streamlit Secrets 或环境变量中配置后刷新。",
        "sample_header": "#### 💡 试试这样问",
        "samples": [
            "根据 Employment Act 1955，加班费（Overtime）怎么计算？哪些员工适用？",
            "OSHA 2022 修订案（Act A1648）生效后，雇主的最高罚款提高到了多少？",
            "员工被无理解雇（Unfair Dismissal），根据 Industrial Relations Act 1967 多少天内可以申诉？",
            "马来西亚法定最低退休年龄是多少岁？有哪些例外情况？",
        ],
        "sources_label": "📖 参考法令文件来源",
        "chat_placeholder": "请输入您关于马来西亚劳工法令的问题...",
        "spinner_text": "正在检索相关法条与修订案...",
        "empty_answer": "未生成有效回答，请尝试换一种问法。",
        "limit_reached": f"当前会话已达到提问上限（{MAX_QUESTIONS_PER_SESSION} 次），请刷新页面后继续。",
        "cooldown_msg": "提问过于频繁，请等待 {wait} 秒后再试。",
        "too_long": f"问题字数过长（最多 {MAX_INPUT_CHARS} 字），请精简后再提问。",
        "global_rpm": "当前咨询人数较多，请等待 {wait} 秒后再试。",
        "global_rpd": "今日全站免费问答额度已达上限，请明天再试。",
        "client_limit_reached": f"您当前的 IP/设备在 24 小时内已达到 {PER_CLIENT_MAX_24H} 次提问上限，请稍后再试。",
        "quota_badge": "📊 24 小时剩余次数：**{rem} / {limit}**",
        "captcha_title": "🔒 人机验证",
        "captcha_prompt": "请先完成以下人机验证，验证后方可开始聊天。\n\n请计算：**{a} + {b} = ?**",
        "captcha_placeholder": "请输入计算结果",
        "captcha_btn": "验证并开始聊天",
        "captcha_err": "答案不正确，请重试。",
        "contact": "💬 **联系作者 / 反馈**：[GitHub (@WilChew)](https://github.com/WilChew) · [提交问题 Issue](https://github.com/WilChew/malaysia-labor-law-ai/issues)",
        "error_prefix": "请求失败：",
    },
    "Bahasa Melayu": {
        "page_title": "Pembantu AI Undang-Undang Buruh Malaysia",
        "title": "⚖️ Pembantu AI Undang-Undang Buruh Malaysia",
        "caption": "Perundangan Persekutuan Malaysia Rasmi (8 Akta Utama + 5 Akta Pindaan sehingga Dis 2026)",
        "intro_desc": "Pembantu soal jawab AI yang merangkumi 8 akta utama buruh & keselamatan sosial Malaysia (Akta Kerja 1955, Akta Perhubungan Perusahaan 1967, KWSP, PERKESO, SIP/EIS, OSHA, Gaji Minimum & Umur Persaraan Minimum) termasuk pindaan 2022–2026.",
        "sidebar_scope_header": "📚 Akta Yang Diliputi",
        "sidebar_scope_body": """
**Akta Utama (Principal Acts):**
- Akta 265: Akta Kerja 1955 *(2023)*
- Akta 177: Akta Perhubungan Perusahaan 1967 *(2021)*
- Akta 732: Akta Majlis Perundingan Gaji Negara 2011 *(2015)*
- Akta 452: Akta KWSP 1991 *(2025)*
- Akta 4: Akta Keselamatan Sosial Pekerja 1969 *(2024)*
- Akta 800: Akta Sistem Insurans Pekerjaan 2017 *(2022)*
- Akta 514: Akta Keselamatan dan Kesihatan Pekerjaan 1994 *(2006)*
- Akta 753: Akta Umur Persaraan Minimum 2012 *(2016)*

**Akta Pindaan Berkaitan (2022–2026):**
- Akta A1648 (Pindaan OSHA 2022/2024)
- Akta A1748 (Pindaan NWCCA 2025)
- Akta A1788 (Pindaan PERKESO 2026)
- Akta A1725 & A1796 (Pindaan SIP/EIS 2024/2026)
""",
        "disclaimer": "**Penafian**: Untuk tujuan rujukan perundangan dan maklumat sahaja. Ia bukan nasihat guaman rasmi. Sila rujuk peguam bertauliah atau JTKSM untuk pertikaian khusus.",
        "clear_btn": "🗑️ Padam",
        "quota_pill": "Baki 24j: {rem} / {limit}",
        "saved_hint": "💾 Sejarah perbualan disimpan secara tempatan dalam pelayar anda",
        "missing_config": "`GEMINI_API_KEY` atau `FILE_SEARCH_STORE_NAME` belum ditetapkan dalam Streamlit Secrets atau pembolehubah persekitaran.",
        "sample_header": "#### 💡 Soalan Pantas",
        "samples": [
            "Bagaimanakah bayaran kerja lebih masa (overtime) dikira di bawah Akta Kerja 1955 dan siapa yang layak?",
            "Apakah penalti maksimum baharu bagi majikan di bawah Pindaan OSHA 2022 (Akta A1648)?",
            "Berapa harikah tempoh untuk pekerja membuat representasi pemecatan tidak adil di bawah Akta Perhubungan Perusahaan 1967?",
            "Berapakah umur persaraan minimum berkanun di Malaysia dan apakah pengecualiannya?",
        ],
        "sources_label": "📖 Sumber Dokumen Perundangan",
        "chat_placeholder": "Tanya soalan mengenai undang-undang buruh Malaysia...",
        "spinner_text": "Sedang mencari peruntukan akta dan pindaan berkaitan...",
        "empty_answer": "Tiada jawapan dijana. Sila cuba ubah soalan anda.",
        "limit_reached": f"Had soalan sesi ({MAX_QUESTIONS_PER_SESSION}) telah dicapai. Sila muat semula halaman untuk meneruskan.",
        "cooldown_msg": "Sila tunggu {wait} saat sebelum bertanya soalan seterusnya.",
        "too_long": f"Soalan terlalu panjang (maksimum {MAX_INPUT_CHARS} aksara). Sila ringkaskan.",
        "global_rpm": "Terlalu ramai pengguna bertanya buat masa ini. Sila cuba lagi dalam {wait} saat.",
        "global_rpd": "Had kuota harian perkhidmatan telah dicapai. Sila cuba lagi esok.",
        "client_limit_reached": f"IP/peranti anda telah mencapai had 24 jam ({PER_CLIENT_MAX_24H} soalan). Sila cuba lagi nanti.",
        "quota_badge": "📊 Baki Had (24 jam): **{rem} / {limit}**",
        "captcha_title": "🔒 Pengesahan",
        "captcha_prompt": "Sila lengkapkan pengesahan ringkas ini sebelum memulakan perbualan.\n\nKira: **{a} + {b} = ?**",
        "captcha_placeholder": "Masukkan jawapan",
        "captcha_btn": "Sahkan & Mula",
        "captcha_err": "Jawapan tidak tepat. Sila cuba lagi.",
        "contact": "💬 **Hubungi / Maklum Balas**: [GitHub (@WilChew)](https://github.com/WilChew) · [Laporkan Isu](https://github.com/WilChew/malaysia-labor-law-ai/issues)",
        "error_prefix": "Permintaan gagal: ",
    },
}


def inject_custom_css() -> None:
    """Apply modern SaaS chat UI styling and frosted-glass modal backdrop."""
    st.markdown(
        """
        <style>
        :root {
            --accent: #6366f1;
            --accent-solid: #4f46e5;
            --border-subtle: rgba(148, 163, 184, 0.28);
        }
        /* Prevent any horizontal overflow on mobile or desktop */
        html, body, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
            overflow-x: hidden !important;
            max-width: 100% !important;
        }
        /* Clean centered layout (leave room for Streamlit top toolbar) */
        .block-container {
            padding-top: 3.25rem !important;
            padding-bottom: 3rem !important;
            max-width: 860px !important;
        }
        @media (max-width: 768px) {
            .block-container {
                padding-top: 3.5rem !important;
                padding-bottom: 1rem !important;
                padding-left: 0.65rem !important;
                padding-right: 0.65rem !important;
            }
            [data-testid="stVerticalBlock"] {
                gap: 0.5rem !important;
            }
            /* ONLY target the top_bar container, never Quick Questions */
            .st-key-top_bar [data-testid="stHorizontalBlock"] {
                display: flex !important;
                flex-direction: row !important;
                flex-wrap: wrap !important;
                align-items: center !important;
                justify-content: space-between !important;
                gap: 0.35rem !important;
            }
            .st-key-top_bar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(1) {
                flex: 1 1 100% !important;
                width: 100% !important;
            }
            .st-key-top_bar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(2),
            .st-key-top_bar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3) {
                flex: 0 0 auto !important;
                width: auto !important;
            }
            .quota-pill {
                height: 32px !important;
                padding: 0 10px !important;
                font-size: 0.75rem !important;
            }
            .st-key-top_clear_btn button,
            .st-key-top_clear_btn button[data-testid="stBaseButton-primary"] {
                min-height: 32px !important;
                height: 32px !important;
                padding: 0 0.65rem !important;
            }
            .st-key-top_clear_btn button p {
                font-size: 0.76rem !important;
            }
            .hero-card {
                padding: 0.55rem 0.8rem !important;
                margin: 0.15rem 0 0.35rem 0 !important;
                border-radius: 12px !important;
            }
            .hero-card h1 {
                font-size: 1.02rem !important;
                margin-bottom: 0.15rem !important;
            }
            .hero-card p {
                font-size: 0.73rem !important;
                line-height: 1.3 !important;
            }
            h4 {
                font-size: 0.88rem !important;
                margin: 0.15rem 0 !important;
            }
            .stButton > button {
                padding: 0.4rem 0.65rem !important;
                min-height: 34px !important;
                border-radius: 10px !important;
            }
            .stButton > button div,
            .stButton > button p {
                font-size: 0.75rem !important;
                line-height: 1.28 !important;
            }
            /* Compact modal cleanly without overlapping text */
            [data-testid="stDialog"] > div {
                padding: 0.5rem !important;
            }
            [data-testid="stDialog"] [role="dialog"] {
                padding: 0.75rem 0.9rem !important;
                max-width: 94vw !important;
                max-height: 90dvh !important;
            }
            [data-testid="stDialog"] [data-testid="stVerticalBlock"] {
                gap: 0.5rem !important;
            }
            [data-testid="stDialog"] h2 {
                font-size: 1.02rem !important;
            }
            [data-testid="stDialog"] .modal-intro {
                font-size: 0.74rem;
                line-height: 1.35;
                opacity: 0.85;
            }
            [data-testid="stDialog"] .modal-disclaimer {
                font-size: 0.7rem !important;
                line-height: 1.32 !important;
                padding: 0.4rem 0.55rem !important;
            }
        }
        /* Sleek quota pill (high contrast in both Light & Dark mode) */
        .quota-pill {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            height: 38px;
            gap: 7px;
            padding: 0 14px;
            border-radius: 999px;
            background: var(--accent-solid);
            border: 1px solid var(--accent);
            color: #ffffff !important;
            font-size: 0.83rem;
            font-weight: 600;
            white-space: nowrap;
        }
        /* Widen sidebar & tighten vertical spacing */
        @media (min-width: 769px) {
            [data-testid="stSidebar"] {
                min-width: 320px !important;
                max-width: 340px !important;
            }
        }
        [data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {
            padding-top: 1.25rem !important;
        }
        [data-testid="stSidebar"] hr {
            margin: 0.6rem 0 !important;
        }
        [data-testid="stSidebar"] ul {
            margin-top: 0.25rem !important;
            margin-bottom: 0.5rem !important;
            padding-left: 1.1rem !important;
        }
        [data-testid="stSidebar"] li {
            margin-bottom: 0.2rem !important;
            font-size: 0.86rem !important;
            line-height: 1.35 !important;
        }
        .sidebar-logo {
            display: flex;
            align-items: center;
            gap: 8px;
            font-size: 1rem;
            font-weight: 700;
            line-height: 1.3;
            color: #ffffff !important;
            padding: 0.5rem 0.7rem;
            margin-bottom: 0.65rem;
            border-radius: 10px;
            background: linear-gradient(135deg, #312e81, #1e1b4b);
            border: 1px solid #4f46e5;
        }
        /* Style ONLY the top-right Clear button red & 38px tall */
        .st-key-top_clear_btn button,
        .st-key-top_clear_btn button[data-testid="stBaseButton-primary"],
        .st-key-top_clear_btn button[data-testid="stBaseButton-secondary"] {
            min-height: 38px !important;
            height: 38px !important;
            padding: 0 0.85rem !important;
            display: inline-flex !important;
            align-items: center !important;
            justify-content: center !important;
            background-color: #dc2626 !important;
            border: 1px solid #ef4444 !important;
            color: #ffffff !important;
        }
        .st-key-top_clear_btn button:hover {
            background-color: #b91c1c !important;
            border-color: #f87171 !important;
        }
        .st-key-top_clear_btn button p {
            text-align: center !important;
            white-space: nowrap !important;
            color: #ffffff !important;
        }
        .quota-dot {
            width: 7px;
            height: 7px;
            border-radius: 50%;
            background: #4ade80;
            display: inline-block;
        }
        /* Hero header card (always high-contrast white text on dark gradient) */
        .hero-card {
            background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
            border: 1px solid rgba(99, 102, 241, 0.35);
            border-left: 4px solid var(--accent);
            border-radius: 16px;
            padding: 1.15rem 1.35rem;
            margin: 0.4rem 0 1.1rem 0;
            box-shadow: 0 8px 24px rgba(0, 0, 0, 0.15);
        }
        .hero-card h1 {
            color: #ffffff !important;
            font-size: 1.45rem !important;
            font-weight: 700 !important;
            letter-spacing: -0.01em;
            margin: 0 0 0.3rem 0 !important;
            line-height: 1.3 !important;
        }
        .hero-card p {
            margin: 0 !important;
            color: #cbd5e1 !important;
            font-size: 0.88rem;
            line-height: 1.45;
        }
        /* Adaptive Light/Dark chat bubbles using Streamlit theme vars */
        [data-testid="stChatMessage"] {
            border-radius: 16px;
            padding: 0.95rem 1.1rem;
            margin-bottom: 0.8rem;
            border: 1px solid var(--border-subtle);
            background-color: var(--secondary-background-color);
            line-height: 1.65;
        }
        [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
            background-color: rgba(99, 102, 241, 0.12);
            border-color: rgba(99, 102, 241, 0.32);
        }
        /* Adaptive Light/Dark sample question cards without truncation */
        .stButton > button {
            border-radius: 12px !important;
            padding: 0.75rem 0.95rem !important;
            min-height: 52px;
            height: auto !important;
            border: 1px solid var(--border-subtle) !important;
            background-color: var(--secondary-background-color) !important;
            color: var(--text-color) !important;
            transition: border-color 0.2s ease, transform 0.15s ease;
        }
        .stButton > button div,
        .stButton > button p {
            white-space: normal !important;
            word-break: break-word !important;
            overflow: visible !important;
            text-overflow: unset !important;
            text-align: left !important;
            line-height: 1.45 !important;
            font-size: 0.88rem !important;
            color: inherit !important;
        }
        .stButton > button:hover {
            border-color: var(--accent) !important;
            transform: translateY(-1px);
        }
        /* Frosted-glass transparent modal backdrop & mobile-friendly sizing */
        [data-testid="stDialog"] {
            background-color: rgba(15, 23, 42, 0.48) !important;
            backdrop-filter: blur(14px) saturate(140%) !important;
            -webkit-backdrop-filter: blur(14px) saturate(140%) !important;
        }
        [data-testid="stDialog"] > div {
            align-items: center !important;
            justify-content: center !important;
            padding: 0.75rem !important;
        }
        [data-testid="stDialog"] [role="dialog"] {
            border-radius: 18px !important;
            border: 1px solid rgba(148, 163, 184, 0.28) !important;
            box-shadow: 0 24px 60px rgba(0, 0, 0, 0.45) !important;
            max-height: 90dvh !important;
            overflow-y: auto !important;
        }
        [data-testid="stDialog"] button[aria-label="Close"] {
            display: none !important;
        }
        .modal-disclaimer {
            font-size: 0.75rem;
            line-height: 1.35;
            padding: 0.45rem 0.65rem;
            border-radius: 8px;
            background: rgba(245, 158, 11, 0.14);
            border: 1px solid rgba(245, 158, 11, 0.35);
            margin: 0.15rem 0 0.25rem 0;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def get_config(key: str) -> str:
    """Read config from Streamlit secrets first, then environment variables."""
    try:
        if key in st.secrets:
            return str(st.secrets[key]).strip()
    except Exception:
        pass
    return os.environ.get(key, "").strip()


@st.cache_resource
def get_genai_client(api_key: str) -> genai.Client:
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS),
    )


def get_model_chain() -> list[str]:
    """Return ordered list of models to try (supports GEMINI_MODELS or GEMINI_MODEL override)."""
    models_str = get_config("GEMINI_MODELS")
    if models_str:
        parsed = [m.strip() for m in models_str.split(",") if m.strip()]
        if parsed:
            return parsed
    single = get_config("GEMINI_MODEL")
    if single:
        return [single] + [m for m in DEFAULT_MODELS if m != single]
    return DEFAULT_MODELS


def is_fallback_worthy(exc: Exception) -> bool:
    """Only fall back on rate-limit, transient server, or model-availability errors."""
    msg = str(exc).lower()
    if any(k in msg for k in ("api_key_invalid", "permission_denied", "401", "403")):
        return False
    return any(
        k in msg
        for k in (
            "429",
            "resource_exhausted",
            "503",
            "504",
            "unavailable",
            "404",
            "not_found",
            "500",
            "timeout",
            "timed out",
            "deadline",
            "overloaded",
        )
    )


def generate_with_fallback(
    client: genai.Client,
    contents: list[types.Content],
    store_name: str,
) -> tuple[types.GenerateContentResponse, str]:
    """Call Gemini File Search, automatically falling back across models on quota/availability errors."""
    last_exc: Exception | None = None
    for model_id in get_model_chain():
        try:
            response = client.models.generate_content(
                model=model_id,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                    temperature=0.2,
                    tools=[
                        types.Tool(
                            file_search=types.FileSearch(
                                file_search_store_names=[store_name]
                            )
                        )
                    ],
                ),
            )
            return response, model_id
        except Exception as exc:
            last_exc = exc
            if not is_fallback_worthy(exc):
                raise
            continue
    assert last_exc is not None
    raise last_exc


def extract_sources(response: types.GenerateContentResponse) -> list[str]:
    """Extract unique document titles from Gemini File Search grounding metadata."""
    sources: list[str] = []
    seen: set[str] = set()
    try:
        candidates = response.candidates or []
        if not candidates:
            return sources
        grounding = candidates[0].grounding_metadata
        if not grounding or not grounding.grounding_chunks:
            return sources
        for chunk in grounding.grounding_chunks:
            ctx = getattr(chunk, "retrieved_context", None)
            if ctx and getattr(ctx, "title", None):
                title = ctx.title.strip()
                if title not in seen:
                    seen.add(title)
                    sources.append(title)
    except Exception:
        pass
    return sources


def build_contents(history: list[dict[str, str]], new_prompt: str) -> list[types.Content]:
    """Convert recent chat history + new user prompt into Gemini Content objects."""
    contents: list[types.Content] = []
    for msg in history[-12:]:
        role = "user" if msg["role"] == "user" else "model"
        contents.append(
            types.Content(role=role, parts=[types.Part.from_text(text=msg["content"])])
        )
    contents.append(
        types.Content(role="user", parts=[types.Part.from_text(text=new_prompt)])
    )
    return contents


def get_client_id() -> str:
    """Identify caller by IP address (or browser fingerprint fallback)."""
    try:
        ip = getattr(st.context, "ip_address", None)
        if ip:
            return f"ip:{ip}"
    except Exception:
        pass
    try:
        headers = st.context.headers
        xff = headers.get("X-Forwarded-For") or headers.get("x-forwarded-for")
        if xff:
            return f"ip:{xff.split(',')[0].strip()}"
        real_ip = headers.get("X-Real-Ip") or headers.get("x-real-ip")
        if real_ip:
            return f"ip:{real_ip.strip()}"
        ua = headers.get("User-Agent") or headers.get("user-agent") or ""
        lang = headers.get("Accept-Language") or headers.get("accept-language") or ""
        fp = hashlib.sha256(f"{ua}|{lang}".encode("utf-8")).hexdigest()[:16]
        return f"fp:{fp}"
    except Exception:
        return "fp:unknown"


class GlobalRateLimiter:
    """Thread-safe server-wide RPM, RPD, and per-IP/device 24h limiter."""

    def __init__(self, max_rpm: int, max_rpd: int, max_client_24h: int) -> None:
        self.max_rpm = max_rpm
        self.max_rpd = max_rpd
        self.max_client_24h = max_client_24h
        self._lock = threading.Lock()
        self._minute_window: deque[float] = deque()
        self._day_str: str = self._today()
        self._day_count: int = 0
        self._client_windows: dict[str, deque[float]] = {}

    @staticmethod
    def _today() -> str:
        return datetime.now(MYT).strftime("%Y-%m-%d")

    def _prune_client(self, client_id: str, now: float) -> deque[float]:
        q = self._client_windows.setdefault(client_id, deque())
        while q and now - q[0] >= PER_CLIENT_WINDOW_SECONDS:
            q.popleft()
        return q

    def get_remaining_24h(self, client_id: str) -> tuple[int, int]:
        now = time.time()
        with self._lock:
            q = self._prune_client(client_id, now)
            return max(0, self.max_client_24h - len(q)), self.max_client_24h

    def check_and_consume(self, client_id: str, t: dict) -> str | None:
        now = time.time()
        with self._lock:
            today = self._today()
            if today != self._day_str:
                self._day_str = today
                self._day_count = 0

            if self._day_count >= self.max_rpd:
                return t["global_rpd"]

            client_q = self._prune_client(client_id, now)
            if len(client_q) >= self.max_client_24h:
                return t["client_limit_reached"]

            while self._minute_window and now - self._minute_window[0] >= 60.0:
                self._minute_window.popleft()

            if len(self._minute_window) >= self.max_rpm:
                wait = int(60.0 - (now - self._minute_window[0])) + 1
                return t["global_rpm"].format(wait=max(wait, 1))

            self._minute_window.append(now)
            self._day_count += 1
            client_q.append(now)
            return None


@st.cache_resource
def get_global_limiter() -> GlobalRateLimiter:
    return GlobalRateLimiter(
        max_rpm=GLOBAL_MAX_RPM,
        max_rpd=GLOBAL_MAX_RPD,
        max_client_24h=PER_CLIENT_MAX_24H,
    )


def check_rate_limit(t: dict, prompt: str, client_id: str) -> str | None:
    """Enforce input length (TPM), per-session cooldown, per-IP 24h cap, and global RPM/RPD."""
    if len(prompt.strip()) > MAX_INPUT_CHARS:
        return t["too_long"]

    count = st.session_state.get("question_count", 0)
    if count >= MAX_QUESTIONS_PER_SESSION:
        return t["limit_reached"]

    last_ts = st.session_state.get("last_ask_ts", 0.0)
    elapsed = time.time() - last_ts
    if elapsed < COOLDOWN_SECONDS:
        wait = int(COOLDOWN_SECONDS - elapsed) + 1
        return t["cooldown_msg"].format(wait=wait)

    return get_global_limiter().check_and_consume(client_id, t)


def sync_local_history(local_s: LocalStorage) -> None:
    """Load chat history from browser localStorage once available."""
    if st.session_state.get("history_loaded"):
        return
    try:
        raw = local_s.getItem(LOCAL_STORAGE_KEY)
        if raw is None:
            return
        parsed = json.loads(raw) if isinstance(raw, str) else raw
        if isinstance(parsed, list):
            st.session_state.messages = [
                m for m in parsed if isinstance(m, dict) and "role" in m and "content" in m
            ][-MAX_STORED_MESSAGES:]
        st.session_state.history_loaded = True
    except Exception:
        st.session_state.history_loaded = True


def save_local_history(local_s: LocalStorage) -> None:
    """Persist recent chat messages to browser localStorage."""
    try:
        payload = json.dumps(
            st.session_state.messages[-MAX_STORED_MESSAGES:],
            ensure_ascii=False,
        )
        local_s.setItem(LOCAL_STORAGE_KEY, payload, key="ls_save")
    except Exception:
        pass


@st.dialog("🔒 Verification", dismissible=False)
def open_verification_dialog() -> None:
    """Modal popup for quick math check before accessing the chat."""
    lang = st.segmented_control(
        "Language",
        options=["English", "中文", "Bahasa Melayu"],
        default=st.session_state.get("ui_lang", "English"),
        key="dialog_lang",
        label_visibility="collapsed",
    ) or st.session_state.get("ui_lang", "English")
    st.session_state.ui_lang = lang
    t = UI_TEXT[lang]

    disclaimer_html = t["disclaimer"].replace("**", "")
    st.markdown(
        f"""
        <div class="modal-intro" style="margin-bottom: 8px;">
            <strong>{t["title"]}</strong><br>{t["intro_desc"]}
        </div>
        <div class="modal-disclaimer" style="margin-top: 6px; margin-bottom: 8px;">
            {disclaimer_html}
        </div>
        """,
        unsafe_allow_html=True,
    )

    a = st.session_state.captcha_a
    b = st.session_state.captcha_b
    st.markdown(t["captcha_prompt"].format(a=a, b=b))
    with st.form("human_check_form", clear_on_submit=True):
        ans = st.text_input(
            "Answer",
            placeholder=t["captcha_placeholder"],
            label_visibility="collapsed",
        )
        submitted = st.form_submit_button(t["captcha_btn"], type="primary", use_container_width=True)
        if submitted:
            if ans.strip().isdigit() and int(ans.strip()) == a + b:
                st.session_state.human_verified = True
                st.rerun()
            else:
                st.session_state.captcha_a = random.randint(1, 9)
                st.session_state.captcha_b = random.randint(1, 9)
                st.error(t["captcha_err"])
    st.caption(t["contact"])


def main() -> None:
    st.set_page_config(
        page_title="Malaysia Labor Law AI Assistant",
        page_icon="⚖️",
        layout="centered",
    )
    inject_custom_css()

    if "ui_lang" not in st.session_state:
        st.session_state.ui_lang = "English"
    if "human_verified" not in st.session_state:
        st.session_state.human_verified = False
    if "captcha_a" not in st.session_state:
        st.session_state.captcha_a = random.randint(1, 9)
        st.session_state.captcha_b = random.randint(1, 9)
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "history_loaded" not in st.session_state:
        st.session_state.history_loaded = False
    if "question_count" not in st.session_state:
        st.session_state.question_count = 0
    if "last_ask_ts" not in st.session_state:
        st.session_state.last_ask_ts = 0.0

    local_s = LocalStorage()
    sync_local_history(local_s)

    client_id = get_client_id()
    limiter = get_global_limiter()
    rem_24h, limit_24h = limiter.get_remaining_24h(client_id)

    lang = st.session_state.ui_lang
    t = UI_TEXT[lang]

    def render_quota_pill(rem: int, limit: int) -> str:
        return (
            f'<div class="quota-pill"><span class="quota-dot"></span>'
            f'{t["quota_pill"].format(rem=rem, limit=limit)}</div>'
        )

    # Top bar wrapped in keyed container so mobile CSS only targets this bar
    with st.container(key="top_bar"):
        top_col1, top_col2, top_col3 = st.columns([2.1, 1.15, 0.85], vertical_alignment="center")
        with top_col1:
            lang = st.segmented_control(
                "Language",
                options=["English", "中文", "Bahasa Melayu"],
                default=st.session_state.ui_lang,
                key="main_lang",
                label_visibility="collapsed",
            ) or st.session_state.ui_lang
            st.session_state.ui_lang = lang
            t = UI_TEXT[lang]
        with top_col2:
            quota_placeholder = st.empty()
            quota_placeholder.markdown(render_quota_pill(rem_24h, limit_24h), unsafe_allow_html=True)
        with top_col3:
            if st.button(t["clear_btn"], key="top_clear_btn", type="primary", use_container_width=True):
                st.session_state.messages = []
                st.session_state.history_loaded = True
                try:
                    local_s.setItem(LOCAL_STORAGE_KEY, "[]", key="ls_clear")
                except Exception:
                    pass

    # Hero Header Card (visible softly behind frosted-glass modal, crisp after verification)
    st.markdown(
        f"""
        <div class="hero-card">
            <h1>{t['title']}</h1>
            <p>{t['caption']}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    api_key = get_config("GEMINI_API_KEY")
    store_name = get_config("FILE_SEARCH_STORE_NAME")

    with st.sidebar:
        st.markdown(
            '<div class="sidebar-logo">⚖️ Malaysia Labor Law AI Assistant</div>',
            unsafe_allow_html=True,
        )
        sidebar_quota_placeholder = st.empty()
        sidebar_quota_placeholder.markdown(render_quota_pill(rem_24h, limit_24h), unsafe_allow_html=True)
        st.caption(t["saved_hint"])
        st.divider()
        st.markdown(f"**{t['sidebar_scope_header']}**")
        st.markdown(t["sidebar_scope_body"])
        st.divider()
        st.warning(t["disclaimer"])
        st.markdown(t["contact"])

    if not api_key or not store_name:
        st.error(t["missing_config"])
        st.stop()

    selected_sample: str | None = None
    samples_placeholder = st.empty()
    if not st.session_state.messages:
        with samples_placeholder.container():
            st.markdown(t["sample_header"])
            cols = st.columns(2)
            for idx, q in enumerate(t["samples"]):
                if cols[idx % 2].button(q, key=f"sample_{lang}_{idx}", use_container_width=True):
                    selected_sample = q

    for msg in st.session_state.messages:
        avatar = "🧑‍💼" if msg["role"] == "user" else "⚖️"
        with st.chat_message(msg["role"], avatar=avatar):
            st.markdown(msg["content"])

    user_input = st.chat_input(t["chat_placeholder"])
    prompt = selected_sample or user_input

    # Show frosted-glass modal over the redesigned UI until verified
    if not st.session_state.human_verified:
        open_verification_dialog()
        return

    # Keep initial empty-chat view scrolled to the very top (counteract st.chat_input auto-scroll)
    if not st.session_state.messages and not prompt:
        components.html(
            """
            <script>
            (function() {
                const scrollTop = () => {
                    window.parent.scrollTo(0, 0);
                    ['[data-testid="stMain"]', '[data-testid="stAppViewContainer"]', 'section.main'].forEach(sel => {
                        const el = window.parent.document.querySelector(sel);
                        if (el) el.scrollTop = 0;
                    });
                };
                scrollTop();
                setTimeout(scrollTop, 80);
                setTimeout(scrollTop, 250);
            })();
            </script>
            """,
            height=0,
        )

    if prompt:
        samples_placeholder.empty()
        limit_err = check_rate_limit(t, prompt, client_id)
        if limit_err:
            st.warning(limit_err)
            st.stop()

        rem_after, limit_after = limiter.get_remaining_24h(client_id)
        quota_placeholder.markdown(render_quota_pill(rem_after, limit_after), unsafe_allow_html=True)
        sidebar_quota_placeholder.markdown(render_quota_pill(rem_after, limit_after), unsafe_allow_html=True)

        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user", avatar="🧑‍💼"):
            st.markdown(prompt)

        with st.chat_message("assistant", avatar="⚖️"):
            with st.spinner(t["spinner_text"]):
                try:
                    client = get_genai_client(api_key)
                    contents = build_contents(st.session_state.messages[:-1], prompt)
                    response, used_model = generate_with_fallback(client, contents, store_name)
                    answer = response.text or t["empty_answer"]

                    st.session_state.question_count += 1
                    st.session_state.last_ask_ts = time.time()

                    st.markdown(answer)

                    st.session_state.messages.append(
                        {"role": "assistant", "content": answer}
                    )
                    save_local_history(local_s)
                except Exception as exc:
                    st.error(f"{t['error_prefix']}{exc}")


if __name__ == "__main__":
    main()
