import html
import json
import re
import uuid
import streamlit as st

from db import (
    init_db,
    list_documents,
    get_versions,
    register_brief_document,
    save_original,
    save_version,
    update_version_audit,
)
from engine import (
    chat_with_document,
    create_from_brief,
    create_long_from_brief,
    edit_document,
    extract_text,
    text_to_speech_mp3,
    transcribe_voice,
    translate_document,
    verify_document,
)
from renderer import pdf_to_preview_images, render_pdf
from video_gen import create_explainer_video

st.set_page_config(page_title="DocStudio", layout="wide")
init_db()


def inject_dark_blue_theme():
    st.markdown(
        """
        <style>
        /* Main deep-navy gradient background */
        .stApp {
            background: radial-gradient(circle at top left, #0f1e3a 0%, #070d1c 55%, #040812 100%);
            color: #e2e8f0;
        }

        /* Sidebar glass styling */
        section[data-testid="stSidebar"] {
            background: rgba(11, 18, 35, 0.92);
            border-right: 1px solid rgba(56, 189, 248, 0.16);
        }

        /* Main title gradient */
        h1 {
            background: linear-gradient(90deg, #ffffff 0%, #7dd3fc 60%, #38bdf8 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            font-weight: 700 !important;
            letter-spacing: -0.02em;
            padding-bottom: 0.25rem;
        }

        /* Section subheaders */
        h2, h3 {
            color: #f1f5f9 !important;
            font-weight: 600 !important;
            letter-spacing: -0.01em;
        }

        /* Glassmorphic containers & expanders */
        div[data-testid="stExpander"],
        div[data-testid="stVerticalBlockBorderWrapper"] {
            background: rgba(15, 23, 42, 0.65);
            border: 1px solid rgba(56, 189, 248, 0.18);
            border-radius: 12px;
        }

        /* Primary buttons — sky-blue gradient + glow */
        button[kind="primary"] {
            background: linear-gradient(135deg, #0284c7 0%, #0ea5e9 100%) !important;
            border: 1px solid rgba(125, 211, 252, 0.35) !important;
            color: #ffffff !important;
            font-weight: 600 !important;
            border-radius: 10px !important;
            box-shadow: 0 4px 16px rgba(14, 165, 233, 0.28);
            transition: all 0.2s ease;
        }
        button[kind="primary"]:hover {
            background: linear-gradient(135deg, #0369a1 0%, #0284c7 100%) !important;
            box-shadow: 0 6px 20px rgba(56, 189, 248, 0.4);
            transform: translateY(-1px);
        }

        /* Secondary buttons */
        button[kind="secondary"] {
            background: rgba(15, 23, 42, 0.85) !important;
            border: 1px solid rgba(56, 189, 248, 0.28) !important;
            color: #bae6fd !important;
            border-radius: 10px !important;
            transition: all 0.2s ease;
        }
        button[kind="secondary"]:hover {
            background: rgba(30, 41, 59, 0.95) !important;
            border-color: #38bdf8 !important;
        }

        /* Text inputs, text areas & selectboxes */
        textarea, input, div[data-baseweb="select"] > div {
            background-color: rgba(15, 23, 42, 0.88) !important;
            border: 1px solid rgba(56, 189, 248, 0.22) !important;
            border-radius: 10px !important;
            color: #f1f5f9 !important;
        }
        textarea:focus, input:focus {
            border-color: #38bdf8 !important;
            box-shadow: 0 0 0 1px rgba(56, 189, 248, 0.35) !important;
        }

        /* Chat message bubbles */
        div[data-testid="stChatMessage"] {
            background: rgba(15, 23, 42, 0.72);
            border: 1px solid rgba(56, 189, 248, 0.14);
            border-radius: 12px;
            padding: 0.75rem 1rem;
            margin-bottom: 0.5rem;
        }

        /* File uploader card */
        section[data-testid="stFileUploaderDropzone"] {
            background: rgba(15, 23, 42, 0.65);
            border: 1.5px dashed rgba(56, 189, 248, 0.38);
            border-radius: 12px;
        }

        /* Metric cards (Accuracy Score) */
        div[data-testid="stMetric"] {
            background: rgba(15, 23, 42, 0.78);
            border: 1px solid rgba(56, 189, 248, 0.24);
            border-radius: 12px;
            padding: 0.75rem 1rem;
        }

        /* Subtle dividers */
        hr {
            border-color: rgba(56, 189, 248, 0.16) !important;
        }

        /* Hide default Streamlit footer & menu chrome */
        #MainMenu { visibility: hidden; }
        footer { visibility: hidden; }
        </style>
        """,
        unsafe_allow_html=True,
    )


inject_dark_blue_theme()

if "doc_id" not in st.session_state:
    st.session_state.doc_id = None
if "source_text" not in st.session_state:
    st.session_state.source_text = ""
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []


def _strip_html(text: str) -> str:
    """Fallback plain-text extractor for chat/video/TTS when opening a saved document."""
    cleaned = re.sub(r"<svg.*?</svg>", " ", text, flags=re.S | re.I)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


st.title("DocStudio")

with st.sidebar:
    st.header("1. Theme & Workspace")
    theme = st.selectbox("PDF Theme", ["academic", "corporate", "minimal"])
    mode = st.radio(
        "Action",
        [
            "Upload & Edit Document",
            "Create PDF from Brief",
            "Chat with Document",
            "AI Video Explainer",
            "Read PDF Aloud (TTS)",
            "Open Saved Document",
        ],
    )

    if mode == "Upload & Edit Document":
        uploaded = st.file_uploader(
            "Upload PDF, DOCX, or TXT", type=["pdf", "docx", "txt"]
        )
        if uploaded and st.button("Load Document Safely", type="primary"):
            doc_id = str(uuid.uuid4())[:8]
            orig_path = save_original(doc_id, uploaded.name, uploaded.getvalue())
            raw_text = extract_text(orig_path)

            blocks = []
            for p in raw_text.split("\n\n"):
                p = p.strip()
                if p == "---PAGE_BREAK---":
                    blocks.append('<div style="page-break-after: always;"></div>')
                elif p:
                    blocks.append(f"<p>{html.escape(p)}</p>")

            initial_html = f"<h1>{html.escape(uploaded.name)}</h1>\n" + "\n".join(blocks)
            save_version(
                doc_id,
                "Original upload preserved",
                initial_html,
                theme,
                change_summary="Imported original document without modifying source file.",
            )
            st.session_state.doc_id = doc_id
            st.session_state.source_text = raw_text
            st.session_state.chat_history = []
            st.success(f"Loaded! Original saved read-only at `{orig_path}`.")

    elif mode == "Create PDF from Brief":
        brief_title = st.text_input("Document Title", value="New Project Report")
        brief_text = st.text_area(
            "Enter your brief (goals, audience, key points, examples needed):",
            height=180,
        )
        num_sections = st.slider(
            "Target Sections (12+ ≈ 20+ pages)", min_value=2, max_value=18, value=12
        )
        if st.button("Generate Themed Draft", type="primary") and brief_text.strip():
            doc_id = str(uuid.uuid4())[:8]
            register_brief_document(doc_id, brief_title)
            if num_sections <= 4:
                with st.spinner("Generating concise draft..."):
                    generated_html, summary = create_from_brief(
                        f"Title: {brief_title}\n\n{brief_text}", theme
                    )
            else:
                progress = st.progress(0, text="Building report outline...")

                def _update(i, total, title):
                    progress.progress(
                        i / total, text=f"Writing section {i}/{total}: {title}"
                    )

                generated_html, summary = create_long_from_brief(
                    f"Title: {brief_title}\n\n{brief_text}",
                    theme,
                    target_sections=num_sections,
                    progress_cb=_update,
                )
                progress.empty()

            save_version(
                doc_id,
                f"Created from brief: {brief_title}",
                generated_html,
                theme,
                change_summary=summary,
            )
            st.session_state.doc_id = doc_id
            st.session_state.source_text = brief_text
            st.session_state.chat_history = []
            st.success("Initial themed draft created!")

    elif mode == "Chat with Document":
        st.caption("Upload a document to chat with, or use the currently open document.")
        chat_upload = st.file_uploader(
            "Upload PDF, DOCX, or TXT for Chat",
            type=["pdf", "docx", "txt"],
            key="chat_uploader",
        )
        if chat_upload and st.button("Load for Chat", type="primary"):
            doc_id = str(uuid.uuid4())[:8]
            orig_path = save_original(doc_id, chat_upload.name, chat_upload.getvalue())
            raw_text = extract_text(orig_path)

            blocks = []
            for p in raw_text.split("\n\n"):
                p = p.strip()
                if p == "---PAGE_BREAK---":
                    blocks.append('<div style="page-break-after: always;"></div>')
                elif p:
                    blocks.append(f"<p>{html.escape(p)}</p>")

            initial_html = f"<h1>{html.escape(chat_upload.name)}</h1>\n" + "\n".join(blocks)
            save_version(
                doc_id,
                "Original upload preserved (Chat)",
                initial_html,
                theme,
                change_summary="Imported for Chat with Document.",
            )
            st.session_state.doc_id = doc_id
            st.session_state.source_text = raw_text
            st.session_state.chat_history = []
            st.success(f"Loaded `{chat_upload.name}` for chat!")

    elif mode == "AI Video Explainer":
        st.caption("Upload a document to turn into a video, or use the currently open document.")
        vid_upload = st.file_uploader(
            "Upload PDF, DOCX, or TXT for Video",
            type=["pdf", "docx", "txt"],
            key="video_uploader",
        )
        if vid_upload and st.button("Load for Video", type="primary"):
            doc_id = str(uuid.uuid4())[:8]
            orig_path = save_original(doc_id, vid_upload.name, vid_upload.getvalue())
            raw_text = extract_text(orig_path)

            blocks = []
            for p in raw_text.split("\n\n"):
                p = p.strip()
                if p == "---PAGE_BREAK---":
                    blocks.append('<div style="page-break-after: always;"></div>')
                elif p:
                    blocks.append(f"<p>{html.escape(p)}</p>")

            initial_html = f"<h1>{html.escape(vid_upload.name)}</h1>\n" + "\n".join(blocks)
            save_version(
                doc_id,
                "Original upload preserved (Video)",
                initial_html,
                theme,
                change_summary="Imported for AI Video Explainer.",
            )
            st.session_state.doc_id = doc_id
            st.session_state.source_text = raw_text
            st.session_state.chat_history = []
            st.success(f"Loaded `{vid_upload.name}` for video!")

    elif mode == "Read PDF Aloud (TTS)":
        st.caption("Upload a document to listen to, or use the currently open document.")
        tts_upload = st.file_uploader(
            "Upload PDF, DOCX, or TXT for Audio",
            type=["pdf", "docx", "txt"],
            key="tts_uploader",
        )
        if tts_upload and st.button("Load for Audio", type="primary"):
            doc_id = str(uuid.uuid4())[:8]
            orig_path = save_original(doc_id, tts_upload.name, tts_upload.getvalue())
            raw_text = extract_text(orig_path)

            blocks = []
            for p in raw_text.split("\n\n"):
                p = p.strip()
                if p == "---PAGE_BREAK---":
                    blocks.append('<div style="page-break-after: always;"></div>')
                elif p:
                    blocks.append(f"<p>{html.escape(p)}</p>")

            initial_html = f"<h1>{html.escape(tts_upload.name)}</h1>\n" + "\n".join(blocks)
            save_version(
                doc_id,
                "Original upload preserved (TTS)",
                initial_html,
                theme,
                change_summary="Imported for Read PDF Aloud (TTS).",
            )
            st.session_state.doc_id = doc_id
            st.session_state.source_text = raw_text
            st.session_state.chat_history = []
            st.success(f"Loaded `{tts_upload.name}` for audio reading!")

    else:
        docs = list_documents()
        if not docs:
            st.info("No saved documents yet.")
        else:
            options = {f"{name} ({doc_id})": doc_id for doc_id, name, _, _ in docs}
            selected_label = st.selectbox("Select document", list(options.keys()))
            if st.button("Open Selected Document", type="primary"):
                st.session_state.doc_id = options[selected_label]
                st.session_state.source_text = ""
                st.session_state.chat_history = []
                st.rerun()

if not st.session_state.doc_id:
    st.info(
        "Use the left sidebar to upload a document, create a themed PDF from a brief, open **Chat with Document**, launch **AI Video Explainer**, or use **Read PDF Aloud (TTS)**."
    )
    st.stop()

versions = get_versions(st.session_state.doc_id)
if not versions:
    st.warning("No versions found for this document.")
    st.stop()

latest_ver, latest_instr, latest_html, latest_theme, latest_summary, latest_audit, _ = versions[0]

# ---------------------------------------------------------
# DEDICATED VIEW: CHAT WITH DOCUMENT
# ---------------------------------------------------------
if mode == "Chat with Document":
    st.subheader(f"Chat with Document (ID: `{st.session_state.doc_id}` — v{latest_ver})")

    q_col1, q_col2, q_col3, q_col4 = st.columns(4)
    quick_prompt = None
    with q_col1:
        if st.button("Summarize PDF", use_container_width=True):
            quick_prompt = "Provide a clear, structured summary of this document with key takeaways and important concepts."
    with q_col2:
        if st.button("Generate 10 MCQs", use_container_width=True):
            quick_prompt = "Generate 10 multiple-choice questions (A, B, C, D) from this document. Put the Answer Key with brief explanations at the end."
    with q_col3:
        if st.button("Generate Q&A", use_container_width=True):
            quick_prompt = "Generate 10 important short-answer and conceptual Question & Answer pairs based on this document."
    with q_col4:
        if st.button("Clear Chat", use_container_width=True):
            st.session_state.chat_history = []
            st.rerun()

    chat_container = st.container(height=480)
    with chat_container:
        if not st.session_state.chat_history:
            st.caption("Ask any question about your document or click one of the quick buttons above.")
        for msg in st.session_state.chat_history:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

    user_chat_input = st.chat_input(
        "Ask a question about the document (e.g., Explain Section 2 simply, make 5 hard MCQs)..."
    )

    final_prompt = quick_prompt or user_chat_input
    if final_prompt:
        doc_text = st.session_state.source_text or _strip_html(latest_html)
        st.session_state.chat_history.append({"role": "user", "content": final_prompt})
        with st.spinner("Reading document and generating response..."):
            answer = chat_with_document(
                doc_text, final_prompt, st.session_state.chat_history[:-1]
            )
        st.session_state.chat_history.append({"role": "assistant", "content": answer})
        st.rerun()

    st.stop()

# ---------------------------------------------------------
# DEDICATED VIEW: AI VIDEO EXPLAINER
# ---------------------------------------------------------
if mode == "AI Video Explainer":
    st.subheader(f"AI Video Explainer (Document: `{st.session_state.doc_id}` — v{latest_ver})")

    v_col1, v_col2, v_col3 = st.columns(3)
    with v_col1:
        num_slides = st.slider("Number of Slides", min_value=3, max_value=10, value=5)
    with v_col2:
        vid_lang = st.selectbox("Script Language", ["English", "Hindi"])
    with v_col3:
        voice_options = {
            "English (India - Female)": "en-IN-NeerjaNeural",
            "English (India - Male)": "en-IN-PrabhatNeural",
            "English (US - Female)": "en-US-AriaNeural",
            "Hindi (India - Female)": "hi-IN-SwaraNeural",
            "Hindi (India - Male)": "hi-IN-MadhurNeural",
        }
        voice_label = st.selectbox("Narrator Voice", list(voice_options.keys()))

    if st.button("Generate Explainer Video (MP4)", type="primary"):
        doc_text = st.session_state.source_text or _strip_html(latest_html)
        out_mp4 = f"storage/versions/{st.session_state.doc_id}_v{latest_ver}_explainer.mp4"
        progress = st.progress(0.0, text="Starting video generation...")

        def _v_update(pct, msg):
            progress.progress(pct, text=msg)

        try:
            mp4_path, storyboard = create_explainer_video(
                doc_text,
                out_mp4,
                num_slides=num_slides,
                language=vid_lang,
                voice=voice_options[voice_label],
                progress_cb=_v_update,
            )
            progress.empty()
            st.success(f"Video generated: **{storyboard.video_title}**")
            st.video(mp4_path)
            with open(mp4_path, "rb") as vf:
                st.download_button(
                    label="Download Explainer Video (.mp4)",
                    data=vf.read(),
                    file_name=f"{st.session_state.doc_id}_explainer.mp4",
                    mime="video/mp4",
                    type="primary",
                )
            with st.expander("View Generated Script & Storyboard"):
                for i, s in enumerate(storyboard.slides, start=1):
                    st.markdown(f"**Slide {i}: {s.slide_title}**")
                    for b in s.bullet_points:
                        st.write(f"- {b}")
                    st.caption(f"Narration: {s.narration}")
        except Exception as e:
            progress.empty()
            st.error(f"Video generation failed: {e}")

    st.stop()

# ---------------------------------------------------------
# DEDICATED VIEW: READ PDF ALOUD (TTS)
# ---------------------------------------------------------
if mode == "Read PDF Aloud (TTS)":
    st.subheader(f"Read PDF Aloud (Document: `{st.session_state.doc_id}` — v{latest_ver})")

    doc_text = st.session_state.source_text or _strip_html(latest_html)
    total_chars = len(doc_text)
    st.caption(f"Document length: **{total_chars:,} characters**")

    t_col1, t_col2 = st.columns(2)
    with t_col1:
        voice_options = {
            "English (India - Female)": "en-IN-NeerjaNeural",
            "English (India - Male)": "en-IN-PrabhatNeural",
            "English (US - Female)": "en-US-AriaNeural",
            "Hindi (India - Female)": "hi-IN-SwaraNeural",
            "Hindi (India - Male)": "hi-IN-MadhurNeural",
        }
        tts_voice_label = st.selectbox("Narrator Voice", list(voice_options.keys()), key="tts_voice")
    with t_col2:
        max_limit = min(max(total_chars, 500), 15000)
        if max_limit > 500:
            max_chars = st.slider(
                "Max characters to read (higher = longer audio)",
                min_value=500,
                max_value=max_limit,
                value=min(total_chars, 4000),
            )
        else:
            max_chars = max(total_chars, 1)

    with st.expander("Preview Text to Be Read"):
        st.text(doc_text[:max_chars])

    if st.button("Generate Speech Audio (MP3)", type="primary"):
        out_mp3 = f"storage/versions/{st.session_state.doc_id}_v{latest_ver}_audio.mp3"
        with st.spinner("Generating natural speech audio..."):
            try:
                mp3_path = text_to_speech_mp3(
                    doc_text[:max_chars],
                    out_mp3,
                    voice=voice_options[tts_voice_label],
                )
                st.success("Audio ready! Press play below or download the MP3.")
                with open(mp3_path, "rb") as af:
                    audio_bytes = af.read()
                st.audio(audio_bytes, format="audio/mp3")
                st.download_button(
                    label="Download Audio (.mp3)",
                    data=audio_bytes,
                    file_name=f"{st.session_state.doc_id}_read_aloud.mp3",
                    mime="audio/mpeg",
                    type="primary",
                )
            except Exception as e:
                st.error(f"Text-to-speech failed: {e}")

    st.stop()

# ---------------------------------------------------------
# EDIT & PDF PREVIEW VIEW
# ---------------------------------------------------------
col_left, col_right = st.columns([1, 1])

with col_left:
    st.subheader(f"Conversational Edits (Current: v{latest_ver})")
    if latest_summary:
        st.caption(f"Last change: {latest_summary}")

    voice_audio = st.audio_input("Speak your instruction (optional)")
    typed_instruction = st.text_area(
        "Or type your instruction:",
        placeholder="Example: Add a summary table comparing the 3 methods, tighten the intro, and add an architecture SVG diagram.",
        height=100,
    )

    if st.button("Apply Edit & Save New Version", type="primary"):
        instruction = typed_instruction.strip()
        if voice_audio and not instruction:
            with st.spinner("Transcribing voice instruction..."):
                instruction = transcribe_voice(voice_audio.getvalue())
                st.info(f"Transcribed voice instruction: {instruction}")

        if not instruction:
            st.warning("Please type or record an instruction first.")
        else:
            with st.spinner("Applying edit and creating new snapshot..."):
                new_html, summary = edit_document(latest_html, instruction)
                save_version(
                    st.session_state.doc_id,
                    instruction,
                    new_html,
                    theme,
                    change_summary=summary,
                )
                st.rerun()

    st.divider()
    st.subheader("Translate Full Document")
    t_col1, t_col2 = st.columns([2, 1])
    with t_col1:
        target_lang = st.selectbox(
            "Select Target Language",
            [
                "Hindi",
                "English",
                "Spanish",
                "French",
                "German",
                "Arabic",
                "Japanese",
                "Chinese (Simplified)",
                "Bengali",
                "Tamil",
                "Custom...",
            ],
        )
        if target_lang == "Custom...":
            target_lang = st.text_input(
                "Enter language name", placeholder="e.g., Marathi, Russian, Korean"
            )

    with t_col2:
        st.write("")
        st.write("")
        translate_clicked = st.button("Translate Full Document", use_container_width=True)

    if translate_clicked and target_lang.strip():
        progress = st.progress(0, text=f"Starting translation to {target_lang}...")

        def _t_update(i, total):
            progress.progress(
                i / total, text=f"Translating part {i}/{total} to {target_lang}..."
            )

        translated_html, summary = translate_document(
            latest_html, target_lang.strip(), progress_cb=_t_update
        )
        progress.empty()

        save_version(
            st.session_state.doc_id,
            f"Translated full document to {target_lang.strip()}",
            translated_html,
            theme,
            change_summary=summary,
        )
        st.success(f"Translated to {target_lang.strip()} and saved as a new version!")
        st.rerun()

    st.divider()
    st.subheader("Pre-Export Fact-Check & Layout Audit")
    if st.button("Run Audit"):
        with st.spinner("Checking factual accuracy and print layout risks..."):
            report = verify_document(latest_html, st.session_state.source_text)
            audit_json = report.model_dump_json(indent=2)
            update_version_audit(st.session_state.doc_id, latest_ver, audit_json)
            latest_audit = audit_json

    if latest_audit:
        audit_data = json.loads(latest_audit)
        st.metric("Accuracy Score", f"{audit_data['accuracy_score']}/100")
        if audit_data["flagged_claims"]:
            st.warning(
                "**Flagged Claims:**\n- " + "\n- ".join(audit_data["flagged_claims"])
            )
        if audit_data["layout_warnings"]:
            st.error(
                "**Layout Warnings:**\n- " + "\n- ".join(audit_data["layout_warnings"])
            )
        if audit_data["recommendations"]:
            st.info(
                "**Recommendations:**\n- " + "\n- ".join(audit_data["recommendations"])
            )

    with st.expander("Version History (Original Always Preserved)"):
        for v_num, v_instr, _, v_theme, v_sum, _, v_time in versions:
            st.markdown(f"**v{v_num}** (`{v_theme}`) — {v_instr}")
            if v_sum:
                st.caption(v_sum)

with col_right:
    st.subheader("Live PDF Preview & Export")
    pdf_path = f"storage/versions/{st.session_state.doc_id}_v{latest_ver}_{theme}.pdf"
    render_pdf(latest_html, theme, pdf_path)

    with open(pdf_path, "rb") as f:
        st.download_button(
            label=f"Export Final PDF (v{latest_ver} - {theme})",
            data=f.read(),
            file_name=f"document_{st.session_state.doc_id}_v{latest_ver}.pdf",
            mime="application/pdf",
            type="primary",
        )

    pages = pdf_to_preview_images(pdf_path)
    st.caption(f"Total PDF pages ready for export: **{len(pages)}**")
    if len(pages) > 1:
        preview_count = st.slider(
            "Pages to preview on screen", 1, len(pages), min(len(pages), 10)
        )
    else:
        preview_count = 1
    for idx, img_bytes in enumerate(pages[:preview_count], start=1):
        st.image(img_bytes, caption=f"Page {idx} of {len(pages)}", use_container_width=True)