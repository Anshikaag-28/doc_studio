# DocStudio

**DocStudio** is a unified, dark-blue Streamlit workspace for intelligent document editing, themed PDF generation, translation, document chat, AI explainer video creation, and natural text-to-speech playback.

## Features

- **Upload & Edit Document:** Safely import PDF, DOCX, or TXT files (with OCR fallback for scanned PDFs). Originals are preserved read-only while conversational or voice edits save as new versions.
- **Create PDF from Brief:** Turn a short prompt into a structured, multi-section report with inline SVG diagrams and print-ready CSS themes (`academic`, `corporate`, `minimal`).
- **Full Document Translation:** Chunk-based translation that preserves HTML tags, tables, and formatting across languages.
- **Chat with Document:** Multi-turn Q&A workspace with one-click Summarize, 10 MCQs (with Answer Key), and Q&A generators.
- **AI Video Explainer:** Converts any document into a narrated 1280×720 HD MP4 video using Gemini storyboards, Matplotlib slides, `edge-tts` voiceovers, and FFmpeg assembly.
- **Read PDF Aloud (TTS):** Converts document text to natural English or Hindi MP3 audio for in-app playback and download.
- **Pre-Export Fact-Check & Layout Audit:** Checks factual accuracy, flags claims, and highlights print-layout risks.
- **Saved Documents & Version History:** Powered by SQLite (`doc_history.db`) with full non-destructive snapshots.

## Tech Stack

| Category | Technologies |
|---|---|
| Frontend / UI | Streamlit, Custom CSS (Dark-Blue Theme) |
| AI & Structured Outputs | Google GenAI SDK (`gemini-3.5-flash-lite`), Pydantic |
| Document Processing | PyMuPDF (`fitz`), `python-docx`, WeasyPrint |
| Database & Storage | SQLite (`doc_history.db`), local read-only backup storage |
| Video & Audio Pipeline | Matplotlib, `edge-tts`, `asyncio`, FFmpeg (`imageio-ffmpeg`) |

## Project Structure

```text
doc_studio/
├── app.py                  # Streamlit UI & workspace routing
├── engine.py               # Ingestion, OCR fallback, AI editing, translation, chat, audit & TTS
├── renderer.py             # HTML/CSS-to-PDF rendering & page previews
├── db.py                   # SQLite versioning & read-only original storage
├── video_gen.py            # Storyboard generation, slide rendering & FFmpeg MP4 assembly
├── themes/                 # CSS stylesheets (academic, corporate, minimal)
├── .streamlit/config.toml  # Dark-blue Streamlit base theme
└── requirements.txt        # Python dependencies
```

## Setup & Installation

### 1. Clone the Repository

```bash
git clone https://github.com/Anshikaag-28/doc_studio.git
cd doc_studio
```

### 2. Create and Activate a Virtual Environment

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Your API Key

Create a `.env` file in the project root directory and add your Gemini API key:

```env
GEMINI_API_KEY=your_api_key_here
```

**Important:** Never upload your `.env` file or expose your API key publicly.

### 5. Run the Application

```bash
streamlit run app.py
```

The application will start locally and provide a URL to open DocStudio in your browser.

## Security & Data Handling

- Original uploaded documents are preserved as read-only backups.
- Edits are saved as separate versions instead of overwriting originals.
- API keys are stored in environment variables.
- Sensitive configuration files and virtual environments should not be committed to GitHub.

## Future Enhancements

- Support for additional document formats.
- More language options for translation and text-to-speech.
- Improved AI-powered fact verification.
- Cloud-based document storage and collaboration.
- Advanced document sharing and export options.

## Author

**Anshika Agarwal**

- GitHub: [@Anshikaag-28](https://github.com/Anshikaag-28)

## License

This project is licensed under the **MIT License**.

You are free to use, copy, modify, merge, publish, distribute, sublicense, and sell copies of this software, subject to the conditions of the MIT License.

See the [MIT License](https://opensource.org/license/mit) for details.