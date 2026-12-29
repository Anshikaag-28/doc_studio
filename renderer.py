import html as html_lib
import re
from datetime import datetime
from pathlib import Path
import fitz  # PyMuPDF
from weasyprint import HTML


def _inject_toc_and_ids(html_body: str) -> tuple[str, str]:
    toc_items = []
    counter = {"idx": 0}

    def _repl(match):
        counter["idx"] += 1
        sec_id = f"sec-{counter['idx']}"
        attrs = match.group(1) or ""
        inner = match.group(2)
        plain_title = re.sub(r"<[^>]+>", "", inner).strip()
        toc_items.append(
            f'<li><a href="#{sec_id}">{html_lib.escape(plain_title)}</a></li>'
        )
        return f'<h2 id="{sec_id}"{attrs}>{inner}</h2>'

    updated_body = re.sub(
        r"<h2([^>]*)>(.*?)</h2>",
        _repl,
        html_body,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not toc_items:
        return "", updated_body

    toc_html = (
        '<div class="toc-page">'
        '<h2>Table of Contents</h2>'
        '<ol class="toc-list">' + "".join(toc_items) + "</ol>"
        '</div>'
        '<div style="page-break-after: always;"></div>'
    )
    return toc_html, updated_body


def _build_cover_page(title: str, subtitle: str = "", version_label: str = "") -> str:
    date_str = datetime.now().strftime("%B %d, %Y")
    sub_html = f'<p class="cover-subtitle">{html_lib.escape(subtitle)}</p>' if subtitle else ""
    meta = f"Version: {html_lib.escape(version_label)} &nbsp;|&nbsp; {date_str}" if version_label else date_str
    return f"""
<div class="cover-page">
    <div class="cover-accent"></div>
    <h1 class="cover-title">{html_lib.escape(title)}</h1>
    {sub_html}
    <div class="cover-meta">{meta}</div>
</div>
<div style="page-break-after: always;"></div>
"""


def render_pdf(
    html_body: str,
    theme_name: str,
    output_pdf_path: str,
    include_cover: bool = False,
    doc_title: str = "Generated Report",
    doc_subtitle: str = "",
    version_label: str = "",
    include_toc: bool = False,
    watermark_text: str = "",
) -> str:
    output_path = Path(output_pdf_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    css_path = Path(f"themes/{theme_name}.css")
    if not css_path.exists():
        css_path = Path("themes/academic.css")

    body_content = html_body
    toc_html = ""
    if include_toc:
        toc_html, body_content = _inject_toc_and_ids(body_content)

    cover_html = _build_cover_page(doc_title, doc_subtitle, version_label) if include_cover else ""

    watermark_div = ""
    if watermark_text.strip():
        watermark_div = f'<div class="watermark">{html_lib.escape(watermark_text.strip())}</div>'

    extra_css = """
    <style>
        .watermark {
            position: fixed;
            top: 40%;
            left: 10%;
            width: 80%;
            text-align: center;
            font-size: 56pt;
            font-weight: bold;
            color: rgba(120, 120, 120, 0.14);
            transform: rotate(-35deg);
            z-index: -1;
            pointer-events: none;
        }
        .cover-page { padding: 80px 30px 40px 30px; text-align: center; }
        .cover-accent { width: 90px; height: 5px; background: #1f3a5f; margin: 0 auto 30px auto; }
        .cover-title { font-size: 28pt; border: none !important; background: none !important; color: #111827 !important; }
        .cover-subtitle { font-size: 13pt; color: #4b5563; margin-bottom: 60px; }
        .cover-meta { font-size: 10pt; color: #6b7280; margin-top: 180px; }
        .toc-list { list-style: none; padding-left: 0; }
        .toc-list li { margin: 6px 0; font-size: 10.5pt; }
        .toc-list a { text-decoration: none; color: #1f3a5f; }
        .toc-list a::after { content: leader('.') target-counter(attr(href), page); color: #555; }
        img { max-width: 100%; height: auto; }
    </style>
    """

    full_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <link rel="stylesheet" href="{css_path.resolve().as_uri()}">
    {extra_css}
</head>
<body>
{watermark_div}
{cover_html}
{toc_html}
{body_content}
</body>
</html>
"""
    HTML(string=full_html, base_url=".").write_pdf(str(output_path))
    return str(output_path)


def pdf_to_preview_images(pdf_path: str, dpi: int = 130) -> list[bytes]:
    doc = fitz.open(pdf_path)
    images = [page.get_pixmap(dpi=dpi).tobytes("png") for page in doc]
    doc.close()
    return images