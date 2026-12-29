import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = "doc_history.db"


def init_db():
    """Initialize SQLite tables for documents and version history."""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS documents (
            id TEXT PRIMARY KEY,
            filename TEXT NOT NULL,
            original_path TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doc_id TEXT NOT NULL,
            version_num INTEGER NOT NULL,
            instruction TEXT NOT NULL,
            html_content TEXT NOT NULL,
            theme TEXT NOT NULL,
            change_summary TEXT,
            fact_check_notes TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (doc_id) REFERENCES documents (id)
        )
        """
    )
    conn.commit()
    conn.close()


def save_original(doc_id: str, filename: str, file_bytes: bytes) -> str:
    """Save uploaded file once to storage/originals/ without ever modifying it."""
    originals_dir = Path("storage/originals")
    originals_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(filename).name
    path = originals_dir / f"{doc_id}_{safe_name}"

    with open(path, "wb") as f:
        f.write(file_bytes)

    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "INSERT INTO documents (id, filename, original_path, created_at) VALUES (?, ?, ?, ?)",
        (doc_id, safe_name, str(path), datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()
    return str(path)


def register_brief_document(doc_id: str, title: str) -> None:
    """Register a document created from a text brief (no uploaded original file)."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "INSERT INTO documents (id, filename, original_path, created_at) VALUES (?, ?, ?, ?)",
        (doc_id, title, "CREATED_FROM_BRIEF", datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()


def save_version(
    doc_id: str,
    instruction: str,
    html_content: str,
    theme: str,
    change_summary: str = "",
    fact_check_notes: str = "",
) -> int:
    """Append a new immutable version snapshot for a document."""
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "SELECT COALESCE(MAX(version_num), 0) FROM versions WHERE doc_id = ?",
        (doc_id,),
    )
    next_ver = cur.fetchone()[0] + 1
    cur.execute(
        """
        INSERT INTO versions (
            doc_id, version_num, instruction, html_content,
            theme, change_summary, fact_check_notes, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            doc_id,
            next_ver,
            instruction,
            html_content,
            theme,
            change_summary,
            fact_check_notes,
            datetime.now().isoformat(),
        ),
    )
    conn.commit()
    conn.close()
    return next_ver


def update_version_audit(doc_id: str, version_num: int, fact_check_notes: str) -> None:
    """Store audit notes for a specific version."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "UPDATE versions SET fact_check_notes = ? WHERE doc_id = ? AND version_num = ?",
        (fact_check_notes, doc_id, version_num),
    )
    conn.commit()
    conn.close()


def get_versions(doc_id: str):
    """Return all versions for a document, newest first."""
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        """
        SELECT version_num, instruction, html_content, theme, change_summary, fact_check_notes, created_at
        FROM versions
        WHERE doc_id = ?
        ORDER BY version_num DESC
        """,
        (doc_id,),
    ).fetchall()
    conn.close()
    return rows


def list_documents():
    """Return all stored documents, newest first."""
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        "SELECT id, filename, original_path, created_at FROM documents ORDER BY created_at DESC"
    ).fetchall()
    conn.close()
    return rows