import asyncio
import subprocess
import textwrap
from pathlib import Path
import edge_tts
import imageio_ffmpeg
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from google.genai import types
from pydantic import BaseModel, Field

from engine import _generate_with_retry


class VideoSlide(BaseModel):
    slide_title: str = Field(description="Short, punchy slide heading (max 8 words).")
    bullet_points: list[str] = Field(
        description="3 to 4 concise key bullet points to display on screen."
    )
    narration: str = Field(
        description="Conversational voiceover script explaining this slide clearly (35 to 60 words)."
    )


class VideoStoryboard(BaseModel):
    video_title: str
    slides: list[VideoSlide]


def generate_storyboard(
    doc_text: str, num_slides: int = 5, language: str = "English"
) -> VideoStoryboard:
    prompt = f"""
Turn the document below into an engaging {num_slides}-slide explainer video storyboard in {language}.
Rules:
- Start with an intro/overview slide, cover the main ideas in the middle slides, and end with a summary/takeaway slide.
- Keep bullet_points short and scannable for a 16:9 presentation slide.
- Make narration natural, clear, and conversational so it sounds great when read aloud.

Document Content:
{doc_text[:18000]}
"""
    resp = _generate_with_retry(
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=VideoStoryboard,
        ),
    )
    return VideoStoryboard.model_validate_json(resp.text)


def _render_slide_image(
    slide: VideoSlide, idx: int, total: int, video_title: str, out_path: Path
) -> str:
    """Render a 1280x720 HD slide PNG using Matplotlib with guaranteed visible text."""
    title = (slide.slide_title or f"Slide {idx}").strip()
    bullets = [str(b).strip() for b in (slide.bullet_points or []) if str(b).strip()]
    print(f"[SLIDE DEBUG] #{idx}/{total}: title={title!r} | bullets={len(bullets)}")

    fig = plt.figure(figsize=(12.8, 7.2), dpi=100, facecolor="#0f172a")
    ax = fig.add_axes([0, 0, 1, 1], facecolor="#0f172a")
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")

    # Top accent bar & bottom footer bar
    ax.axhspan(98, 100, color="#38bdf8")
    ax.axhspan(0, 8, color="#1e293b")

    # Slide title (fig.text avoids axis clipping)
    title_wrapped = "\n".join(textwrap.wrap(title, width=38))
    fig.text(
        0.06, 0.88, title_wrapped,
        color="#ffffff", fontsize=28, fontweight="bold",
        va="top", ha="left",
    )

    # Underline bar
    ax.plot([6, 18], [75, 75], color="#38bdf8", linewidth=4)

    # Bullet points
    y = 0.67
    for b in bullets:
        wrapped = textwrap.wrap(f"- {b}", width=58)
        fig.text(
            0.06, y, "\n".join(wrapped),
            color="#e2e8f0", fontsize=18,
            va="top", ha="left", linespacing=1.4,
        )
        y -= 0.08 * len(wrapped) + 0.05

    # Footer metadata
    footer = (video_title or "Explainer Video").strip()[:70]
    fig.text(0.06, 0.04, footer, color="#94a3b8", fontsize=12, va="center", ha="left")
    fig.text(0.94, 0.04, f"Slide {idx} / {total}", color="#94a3b8", fontsize=12, va="center", ha="right")

    fig.savefig(str(out_path), format="png", dpi=100, facecolor="#0f172a")
    plt.close(fig)
    return str(out_path)


async def _synthesize_audio_async(text: str, voice: str, out_path: Path):
    communicate = edge_tts.Communicate(text=text, voice=voice)
    await asyncio.wait_for(communicate.save(str(out_path)), timeout=25)


def _synthesize_audio(text: str, voice: str, out_path: Path) -> str:
    loop = asyncio.new_event_loop()
    try:
        asyncio.set_event_loop(loop)
        loop.run_until_complete(_synthesize_audio_async(text, voice, out_path))
    finally:
        loop.close()
    return str(out_path)


def create_explainer_video(
    doc_text: str,
    output_mp4_path: str,
    num_slides: int = 5,
    language: str = "English",
    voice: str = "en-IN-NeerjaNeural",
    progress_cb=None,
) -> tuple[str, VideoStoryboard]:
    """Generate storyboard, slides, TTS audio, and assemble a valid MP4 directly with FFmpeg."""
    work_dir = Path("storage/video_temp")
    work_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = Path(output_mp4_path).resolve()
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    if progress_cb:
        progress_cb(0.05, "Step 1/3: Writing video script & storyboard...")
    storyboard = generate_storyboard(doc_text, num_slides=num_slides, language=language)

    segment_paths = []
    total = len(storyboard.slides)

    for idx, slide in enumerate(storyboard.slides, start=1):
        if progress_cb:
            progress_cb(
                0.1 + 0.7 * (idx - 1) / max(total, 1),
                f"Step 2/3: Building slide {idx}/{total}...",
            )
        img_path = (work_dir / f"slide_{idx}.png").resolve()
        audio_path = (work_dir / f"slide_{idx}.mp3").resolve()
        seg_path = (work_dir / f"seg_{idx}.mp4").resolve()

        _render_slide_image(slide, idx, total, storyboard.video_title, img_path)
        _synthesize_audio(slide.narration, voice, audio_path)

        # Combine one static PNG + one MP3 into a clean individual MP4 segment
        cmd = [
            ffmpeg_exe,
            "-y",
            "-loop", "1",
            "-i", str(img_path),
            "-i", str(audio_path),
            "-c:v", "libx264",
            "-preset", "ultrafast",
            "-pix_fmt", "yuv420p",
            "-vf", "scale=1280:720",
            "-r", "24",
            "-c:a", "aac",
            "-b:a", "128k",
            "-shortest",
            str(seg_path),
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        segment_paths.append(seg_path)

    if progress_cb:
        progress_cb(0.9, "Step 3/3: Merging all slides into final MP4...")

    concat_file = (work_dir / "concat_list.txt").resolve()
    with open(concat_file, "w", encoding="utf-8") as f:
        for seg in segment_paths:
            safe_path = str(seg).replace("\\", "/")
            f.write(f"file '{safe_path}'\n")

    concat_cmd = [
        ffmpeg_exe,
        "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(concat_file),
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-pix_fmt", "yuv420p",
        "-vf", "scale=1280:720",
        "-r", "24",
        "-c:a", "aac",
        "-b:a", "128k",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    subprocess.run(concat_cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    if progress_cb:
        progress_cb(1.0, "Video ready!")

    return str(out_mp4), storyboard