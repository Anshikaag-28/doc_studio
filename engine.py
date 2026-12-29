import os
import time
import fitz  # PyMuPDF
from docx import Document
from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai.errors import ServerError
from pydantic import BaseModel, Field

load_dotenv()
API_KEY = os.getenv("GEMINI_API_KEY")
if not API_KEY:
    raise RuntimeError("Missing GEMINI_API_KEY in .env file.")

client = genai.Client(api_key=API_KEY)
MODEL = "gemini-3.5-flash-lite"


def _generate_with_retry(contents, config=None, retries: int = 3):
    """Retry automatically on temporary 503 high-demand errors."""
    for attempt in range(retries):
        try:
            if config is not None:
                return client.models.generate_content(
                    model=MODEL, contents=contents, config=config
                )
            return client.models.generate_content(model=MODEL, contents=contents)
        except ServerError as e:
            if "503" in str(e) and attempt < retries - 1:
                time.sleep(2 ** (attempt + 1))  # waits 2s, then 4s
                continue
            raise


class DocumentOutput(BaseModel):
    html_body: str = Field(
        description="Semantic HTML body content only (no <html>, <head>, or <body> tags). Use h1, h2, h3, p, ul, ol, table, blockquote."
    )
    change_summary: str = Field(
        description="Short bullet-free summary of what was created or modified."
    )
    references: list[str] = Field(
        default_factory=list,
        description="List of formatted references or citations used in the document.",
    )
    needs_diagram: bool = Field(
        default=False,
        description="True if an inline SVG diagram improves understanding or was requested.",
    )
    diagram_svg: str = Field(
        default="",
        description="Clean, minimalist inline <svg viewBox='0 0 640 240'>...</svg> diagram if needs_diagram is true; otherwise empty string.",
    )


class Outline(BaseModel):
    title: str
    sections: list[str] = Field(
        description="List of 12 to 15 detailed chapter/section titles needed for a 20+ page report."
    )


class FactCheckReport(BaseModel):
    accuracy_score: int = Field(description="Overall score from 1 to 100.")
    flagged_claims: list[str] = Field(
        default_factory=list,
        description="Claims that may be unverified, vague, or contradictory to the source text.",
    )
    layout_warnings: list[str] = Field(
        default_factory=list,
        description="PDF print layout risks (wide tables, missing headings, malformed SVG, giant paragraphs).",
    )
    recommendations: list[str] = Field(
        default_factory=list,
        description="Specific actionable edits to improve accuracy and visual layout before exporting.",
    )


def extract_text(file_path: str) -> str:
    """Extract readable text from PDF, DOCX, or TXT files while keeping page breaks."""
    lower = file_path.lower()
    if lower.endswith(".pdf"):
        doc = fitz.open(file_path)
        pages = []
        for i, page in enumerate(doc, start=1):
            text = page.get_text("text").strip()
            if not text:
                text = f"[Page {i} contains scanned image or no selectable text]"
            pages.append(text)
        doc.close()
        return "\n\n---PAGE_BREAK---\n\n".join(pages)
    elif lower.endswith(".docx"):
        doc = Document(file_path)
        return "\n\n".join(p.text.strip() for p in doc.paragraphs if p.text.strip())
    else:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()


def transcribe_voice(audio_bytes: bytes, mime_type: str = "audio/wav") -> str:
    """Transcribe spoken edit instructions using Gemini."""
    resp = _generate_with_retry(
        contents=[
            "Transcribe this spoken document-editing instruction accurately. Output only the plain instruction text.",
            types.Part.from_bytes(data=audio_bytes, mime_type=mime_type),
        ]
    )
    return resp.text.strip()


def _append_references_and_svg(output: DocumentOutput) -> str:
    html = output.html_body.strip()
    if output.needs_diagram and output.diagram_svg.strip().startswith("<svg"):
        html += f"\n<div class='diagram-box'>{output.diagram_svg.strip()}</div>"
    if output.references and "<h2>References</h2>" not in html and "<h3>References</h3>" not in html:
        refs_html = "".join(f"<li>{r}</li>" for r in output.references)
        html += f"\n<h2>References</h2>\n<ol class='references'>{refs_html}</ol>"
    return html


def create_from_brief(brief: str, theme: str) -> tuple[str, str]:
    """Turn a brief into a concise themed HTML document with examples, optional SVG diagram, and references."""
    prompt = f"""
You are an expert technical writer and publication designer.
Create a complete, polished document from the brief below using clean semantic HTML body tags only
(<h1>, <h2>, <h3>, <p>, <ul>, <ol>, <table>, <thead>, <tbody>, <tr>, <th>, <td>, <blockquote>).
Do NOT include <html>, <head>, <style>, or <body> tags.

Theme style: {theme}
Requirements:
- Include a clear title (<h1>), executive summary, structured sections, and concrete practical examples.
- Include a clean, well-proportioned inline <svg viewBox="0 0 640 220" xmlns="http://www.w3.org/2000/svg">...</svg> diagram if a workflow, architecture, or comparison helps explain the topic. Keep text inside SVG legible and uncluttered.
- Provide a list of relevant references/citations (clearly avoid fabricating fake URLs; use standard academic/book/guideline citation styles).

User Brief:
{brief}
"""
    resp = _generate_with_retry(
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=DocumentOutput,
        ),
    )
    parsed = DocumentOutput.model_validate_json(resp.text)
    return _append_references_and_svg(parsed), parsed.change_summary


def create_long_from_brief(
    brief: str, theme: str, target_sections: int = 12, progress_cb=None
) -> tuple[str, str]:
    """Generate a 20+ page PDF by first building an outline, then writing each section separately."""
    outline_prompt = f"""
Create a comprehensive {target_sections}-section outline for an in-depth, publication-grade report (targeting 20+ printed A4 pages).
Each section title should be distinct, technical, and substantial.

Theme: {theme}
Brief:
{brief}
"""
    outline_resp = _generate_with_retry(
        contents=outline_prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=Outline,
        ),
    )
    outline = Outline.model_validate_json(outline_resp.text)

    html_parts = [f"<h1>{outline.title}</h1>"]
    all_refs = []

    for idx, section_title in enumerate(outline.sections, start=1):
        if progress_cb:
            progress_cb(idx, len(outline.sections), section_title)

        section_prompt = f"""
You are writing Section {idx} of {len(outline.sections)} for a 20+ page publication-grade report.
Report Title: {outline.title}
Overall Brief: {brief}
Current Section to Write: {section_title}

Requirements:
- Write 700 to 1,000 words of rich, detailed, non-repetitive prose using semantic HTML ONLY (<h2>, <h3>, <p>, <ul>, <ol>, <table>, <thead>, <tbody>, <tr>, <th>, <td>, <blockquote>).
- Do NOT include <html>, <head>, <body>, or <h1> tags.
- Include at least ONE detailed HTML comparison table OR concrete worked example in this section.
- Set needs_diagram=true and include a clean inline <svg viewBox="0 0 640 220" xmlns="http://www.w3.org/2000/svg">...</svg> diagram for key architecture/workflow sections (at least every 3rd section).
- Include 2–3 relevant academic/industry references in the `references` field (no fabricated URLs).
"""
        sec_resp = _generate_with_retry(
            contents=section_prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=DocumentOutput,
            ),
        )
        parsed = DocumentOutput.model_validate_json(sec_resp.text)

        block = f'<div style="page-break-before: always;"></div>\n{parsed.html_body.strip()}'
        if parsed.needs_diagram and parsed.diagram_svg.strip().startswith("<svg"):
            block += f"\n<div class='diagram-box'>{parsed.diagram_svg.strip()}</div>"
        html_parts.append(block)
        all_refs.extend(parsed.references)

    if all_refs:
        unique_refs = list(dict.fromkeys(all_refs))
        refs_html = "".join(f"<li>{r}</li>" for r in unique_refs)
        html_parts.append(
            f'<div style="page-break-before: always;"></div>\n<h2>References</h2>\n<ol class="references">{refs_html}</ol>'
        )

    summary = f"Generated {len(outline.sections)}-section long-form report with {len(all_refs)} compiled references."
    return "\n\n".join(html_parts), summary


def edit_document(current_html: str, instruction: str) -> tuple[str, str]:
    """Apply a natural-language or transcribed voice edit while preserving untouched content."""
    prompt = f"""
You are a precision document editor. Edit the HTML document below strictly according to the user's instruction.
Rules:
- Preserve all untouched sections, factual data, and structure.
- Return semantic HTML body content only (no <html>, <head>, <style>, or <body> tags).
- If the user asks to add a diagram or visual chart, set needs_diagram=true and output a clean inline SVG.
- If the user asks to format, summarize, rewrite, add a table, or fix references, execute it accurately.

User Instruction:
{instruction}

Current HTML Document:
{current_html}
"""
    resp = _generate_with_retry(
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=DocumentOutput,
        ),
    )
    parsed = DocumentOutput.model_validate_json(resp.text)
    return _append_references_and_svg(parsed), parsed.change_summary


def verify_document(html_content: str, source_context: str = "") -> FactCheckReport:
    """Audit factual consistency and PDF print layout readiness before export."""
    prompt = f"""
Perform a pre-export audit on the HTML document below.
1. Factual Accuracy: Compare claims against the source context (if provided). Flag unsupported numbers, contradictions, missing citations, or overly absolute claims.
2. Layout Check: Check for print/PDF hazards such as overly wide tables, missing <h1>/<h2> hierarchy, broken or malformed <svg> tags, or excessively long unformatted walls of text.
3. Provide an accuracy score (1-100) and concise actionable recommendations.

Source Context:
{source_context[:7000] if source_context else "No external source file uploaded (created from brief)."}

HTML Document:
{html_content}
"""
    resp = _generate_with_retry(
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=FactCheckReport,
        ),
    )
    return FactCheckReport.model_validate_json(resp.text)

def chat_with_document(
    document_text: str, user_message: str, chat_history: list[dict]
) -> str:
    """Answer questions, summarize, generate MCQs, or create Q&A strictly from the active document."""
    # Keep the last 6 messages for short-term conversation context
    recent_history = "\n".join(
        f"{m['role'].upper()}: {m['content']}" for m in chat_history[-6:]
    )

    prompt = f"""
You are a helpful study and research assistant analyzing the document below.
Answer the user's request strictly using the document content. If something is not mentioned in the document, say so clearly.

Format clearly using Markdown:
- For **summaries**: use concise bullet points and bold key takeaways.
- For **MCQs**: provide numbered questions with options A, B, C, D, followed by an **Answer Key** section at the bottom with brief explanations.
- For **Q&A**: provide clear Question / Answer pairs grounded in the text.

Document Content:
{document_text[:25000]}

Recent Conversation:
{recent_history if recent_history else "No previous messages."}

User Request:
{user_message}
"""
    resp = _generate_with_retry(contents=prompt)
    return resp.text.strip()
def translate_document(
    html_content: str, target_language: str, progress_cb=None
) -> tuple[str, str]:
    """Translate the full HTML document chunk-by-chunk while preserving HTML structure and formatting."""
    # Split on page breaks first so each page/section translates cleanly without truncation
    page_break_token = '<div style="page-break-after: always;"></div>'
    if page_break_token in html_content:
        chunks = html_content.split(page_break_token)
        joiner = f"\n{page_break_token}\n"
    else:
        # Fallback: split into manageable blocks if there are no explicit page breaks
        raw_parts = html_content.split("\n\n")
        chunks = []
        current = ""
        for part in raw_parts:
            if len(current) + len(part) > 3500 and current:
                chunks.append(current)
                current = part
            else:
                current = (current + "\n\n" + part).strip()
        if current:
            chunks.append(current)
        joiner = "\n\n"

    translated_chunks = []
    total = len(chunks)

    for idx, chunk in enumerate(chunks, start=1):
        if progress_cb:
            progress_cb(idx, total)

        if not chunk.strip():
            translated_chunks.append(chunk)
            continue

        prompt = f"""
Translate all readable text in the HTML snippet below into {target_language}.
Rules:
- Preserve ALL HTML tags, attributes, inline styles, tables, lists, and <svg> / <img> elements EXACTLY as they are.
- Do NOT add ```html code fences or explanations. Output ONLY the translated HTML snippet.
- Keep technical terms, code, formulas, and proper nouns accurate and natural for {target_language}.

HTML Snippet:
{chunk}
"""
        resp = _generate_with_retry(contents=prompt)
        out = resp.text.strip()
        # Strip accidental markdown fences if the model adds them
        if out.startswith("```"):
            lines = out.splitlines()
            out = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:]).strip()
        translated_chunks.append(out)

    return joiner.join(translated_chunks), f"Translated full document ({total} section(s)) to {target_language}."
import asyncio
from pathlib import Path
import edge_tts


async def _tts_async(text: str, voice: str, out_path: Path):
    communicate = edge_tts.Communicate(text=text, voice=voice)
    await asyncio.wait_for(communicate.save(str(out_path)), timeout=60)


def text_to_speech_mp3(text: str, output_mp3_path: str, voice: str = "en-IN-NeerjaNeural") -> str:
    """Convert document text to a natural-sounding MP3 file using edge-tts."""
    out_path = Path(output_mp3_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Clean whitespace so the narrator reads smoothly
    clean_text = " ".join(text.split())
    if not clean_text:
        raise ValueError("No readable text found to convert to speech.")

    loop = asyncio.new_event_loop()
    try:
        asyncio.set_event_loop(loop)
        loop.run_until_complete(_tts_async(clean_text, voice, out_path))
    finally:
        loop.close()

    return str(out_path)