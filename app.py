"""
Malaysian Labor Law AI Assistant (Streamlit + Gemini File Search)
Covers 8 Principal Acts + 5 un-incorporated Amendment Acts up to December 2026.
"""

from __future__ import annotations

import os
import time
import streamlit as st
from google import genai
from google.genai import types

# --- Configuration ---
MODEL_ID = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
COOLDOWN_SECONDS = 5
MAX_QUESTIONS_PER_SESSION = 25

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
1. **Cite Exact Provisions**: Every legal conclusion must cite the exact Act name, Act number, and Section/Schedule (e.g., `Section 60A(1), Employment Act 1955 [Act 265]`).
2. **Amendment Cross-Check**: Whenever answering about Act 732, Act 4, Act 800, or Act 514, explicitly check `00_Amendments_Summary.md` and the corresponding `Act A...` amendment files. Never present superseded penalties, thresholds, or definitions as current law without noting the amendment.
3. **No Fabrication**: If the retrieved documents do not contain the answer (e.g., Sabah/Sarawak Labour Ordinances, specific Minimum Wages Order P.U.(A) gazettes not in the store, or case law), clearly state that it is not covered in the indexed Acts.
4. **Language**: Respond in the same language as the user's question (Chinese, English, or Bahasa Melayu), while keeping exact statutory terms/section numbers in English for legal precision.
5. **Clarity**: Structure answers with clear bullet points, applicable conditions, and exceptions.
"""

SAMPLE_QUESTIONS = [
    "根据 Employment Act 1955，加班费（Overtime）怎么计算？哪些员工适用？",
    "OSHA 2022 修订案（Act A1648）生效后，雇主的最高罚款提高到了多少？",
    "员工被无理解雇（Unfair Dismissal），根据 Industrial Relations Act 1967 多少天内可以申诉？",
    "马来西亚法定最低退休年龄是多少岁？有哪些例外情况？",
]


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
    return genai.Client(api_key=api_key)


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
    # Keep last 6 turns (12 messages) to stay concise and save tokens
    for msg in history[-12:]:
        role = "user" if msg["role"] == "user" else "model"
        contents.append(
            types.Content(role=role, parts=[types.Part.from_text(text=msg["content"])])
        )
    contents.append(
        types.Content(role="user", parts=[types.Part.from_text(text=new_prompt)])
    )
    return contents


def check_rate_limit() -> str | None:
    """Simple session-based rate limiter to protect free-tier API quota."""
    count = st.session_state.get("question_count", 0)
    if count >= MAX_QUESTIONS_PER_SESSION:
        return f"当前会话已达到提问上限（{MAX_QUESTIONS_PER_SESSION} 次），请刷新页面后继续。"

    last_ts = st.session_state.get("last_ask_ts", 0.0)
    elapsed = time.time() - last_ts
    if elapsed < COOLDOWN_SECONDS:
        wait = int(COOLDOWN_SECONDS - elapsed) + 1
        return f"提问过于频繁，请等待 {wait} 秒后再试。"
    return None


def main() -> None:
    st.set_page_config(
        page_title="马来西亚劳工法令 AI 助手",
        page_icon="⚖️",
        layout="centered",
    )

    st.title("⚖️ 马来西亚劳工法令 AI 助手")
    st.caption("基于马来西亚联邦法律官方文本（8 部主法令 + 5 部至 2026 年 12 月前修订案）| 支持中 / 英 / 马来语提问")

    api_key = get_config("GEMINI_API_KEY")
    store_name = get_config("FILE_SEARCH_STORE_NAME")

    with st.sidebar:
        st.header("📚 收录法令范围")
        st.markdown(
            """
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
            """
        )
        st.divider()
        st.warning(
            "**免责声明**：本工具仅供法律条文检索与学习参考，不构成正式法律意见。具体劳资争议或合规决策，请咨询马来西亚执业律师或劳工局（JTKSM）。"
        )
        if st.button("🗑️ 清空对话记录", use_container_width=True):
            st.session_state.messages = []
            st.rerun()

    if not api_key or not store_name:
        st.error(
            "尚未配置 `GEMINI_API_KEY` 或 `FILE_SEARCH_STORE_NAME`。请在 Streamlit Secrets 或环境变量中配置后刷新。"
        )
        st.stop()

    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "question_count" not in st.session_state:
        st.session_state.question_count = 0
    if "last_ask_ts" not in st.session_state:
        st.session_state.last_ask_ts = 0.0

    # Show sample questions when chat is empty
    selected_sample: str | None = None
    if not st.session_state.messages:
        st.markdown("#### 💡 试试这样问：")
        cols = st.columns(2)
        for idx, q in enumerate(SAMPLE_QUESTIONS):
            if cols[idx % 2].button(q, key=f"sample_{idx}", use_container_width=True):
                selected_sample = q

    # Render chat history
    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("sources"):
                with st.expander("📖 参考法令文件来源"):
                    for src in msg["sources"]:
                        st.markdown(f"- `{src}`")

    user_input = st.chat_input("请输入您关于马来西亚劳工法令的问题...")
    prompt = selected_sample or user_input

    if prompt:
        limit_err = check_rate_limit()
        if limit_err:
            st.warning(limit_err)
            st.stop()

        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.spinner("正在检索相关法条与修订案..."):
                try:
                    client = get_genai_client(api_key)
                    contents = build_contents(st.session_state.messages[:-1], prompt)
                    response = client.models.generate_content(
                        model=MODEL_ID,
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
                    answer = response.text or "未生成有效回答，请尝试换一种问法。"
                    sources = extract_sources(response)

                    st.session_state.question_count += 1
                    st.session_state.last_ask_ts = time.time()

                    st.markdown(answer)
                    if sources:
                        with st.expander("📖 参考法令文件来源"):
                            for src in sources:
                                st.markdown(f"- `{src}`")

                    st.session_state.messages.append(
                        {"role": "assistant", "content": answer, "sources": sources}
                    )
                except Exception as exc:
                    st.error(f"请求失败：{exc}")


if __name__ == "__main__":
    main()
