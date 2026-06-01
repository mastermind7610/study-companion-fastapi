from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from pypdf import PdfReader


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
STATIC_DIR = BASE_DIR / "static"
DB_PATH = DATA_DIR / "study_companion.db"
DEFAULT_POMODORO_FOCUS = 25
DEFAULT_POMODORO_BREAK = 5

DEFAULT_TEXTBOOK_REFS = [
    {
        "title": "Physics for Scientists and Engineers",
        "subject": "physics",
        "file_path": r"C:\Users\Window\Downloads\Physics for Scientists and Engineers 5th edition _ 9780136956297, 9780137344819 _ VitalSource.PDF",
    },
    {
        "title": "Linear Algebra and Its Applications",
        "subject": "linear_algebra",
        "file_path": r"C:\Users\Window\Downloads\Linear Algebra and Its Applications.PDF",
    },
]

TEXTBOOK_CATALOGS = {
    "Physics for Scientists and Engineers": [
        "Chapter 1: Concepts of Motion",
        "Chapter 2: Kinematics in One Dimension",
        "Chapter 3: Vectors",
        "Chapter 4: Kinematics in Two Dimensions",
        "Chapter 5: Force and Motion",
        "Chapter 6: Dynamics I: Motion Along a Line",
        "Chapter 7: Newton's Third Law",
        "Chapter 8: Dynamics II: Motion in a Plane",
        "Chapter 9: Work and Kinetic Energy",
        "Chapter 10: Potential Energy and Energy Conservation",
        "Chapter 11: Momentum and Collisions",
        "Chapter 12: Rotation of a Rigid Body",
        "Chapter 13: Newton's Theory of Gravity",
        "Chapter 14: Fluids",
        "Chapter 15: Oscillations",
    ],
    "Linear Algebra and Its Applications": [
        "Chapter 1: Linear Equations in Linear Algebra",
        "Chapter 2: Matrix Algebra",
        "Chapter 3: Determinants",
        "Chapter 4: Vector Spaces",
        "Chapter 5: Eigenvalues and Eigenvectors",
        "Chapter 6: Orthogonality and Least Squares",
        "Chapter 7: Symmetric Matrices and Quadratic Forms",
        "Chapter 8: The Geometry of Vector Spaces",
        "Chapter 9: Optimization",
        "Chapter 10: Finite-State Markov Chains",
    ],
}

DATA_DIR.mkdir(exist_ok=True)
UPLOAD_DIR.mkdir(exist_ok=True)
STATIC_DIR.mkdir(exist_ok=True)


app = FastAPI(title="Study Companion")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def dict_factory(cursor: sqlite3.Cursor, row: tuple[Any, ...]) -> dict[str, Any]:
    return {column[0]: row[index] for index, column in enumerate(cursor.description)}


def get_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH, timeout=30)
    connection.row_factory = dict_factory
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db() -> None:
    connection = get_connection()
    cursor = connection.cursor()
    cursor.executescript(
        """
        CREATE TABLE IF NOT EXISTS textbooks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            subject TEXT NOT NULL,
            file_path TEXT NOT NULL,
            added_on TEXT NOT NULL,
            source_type TEXT NOT NULL,
            extracted_text TEXT NOT NULL,
            page_count INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS practice_questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            textbook_id INTEGER NOT NULL,
            topic TEXT NOT NULL,
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            source_excerpt TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(textbook_id) REFERENCES textbooks(id)
        );

        CREATE TABLE IF NOT EXISTS study_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_date TEXT NOT NULL,
            subject TEXT NOT NULL,
            topic TEXT NOT NULL,
            chapter TEXT NOT NULL DEFAULT '',
            subchapter TEXT NOT NULL DEFAULT '',
            session_type TEXT NOT NULL DEFAULT '',
            duration_minutes INTEGER NOT NULL,
            score REAL NOT NULL,
            wrong_topics_json TEXT NOT NULL,
            learned TEXT NOT NULL DEFAULT '',
            review_requested INTEGER NOT NULL DEFAULT 0,
            notes TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS review_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject TEXT NOT NULL,
            topic TEXT NOT NULL,
            source_session_id INTEGER NOT NULL,
            mistake_count INTEGER NOT NULL DEFAULT 1,
            repetition_step INTEGER NOT NULL DEFAULT 0,
            last_quality INTEGER NOT NULL DEFAULT 2,
            next_review_on TEXT NOT NULL,
            last_reviewed_on TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(source_session_id) REFERENCES study_sessions(id)
        );
        """
    )
    ensure_study_session_columns(connection)
    connection.commit()
    connection.close()


def ensure_study_session_columns(connection: sqlite3.Connection) -> None:
    cursor = connection.cursor()
    existing_columns = {
        row["name"] for row in cursor.execute("PRAGMA table_info(study_sessions)").fetchall()
    }
    desired_columns = {
        "chapter": "ALTER TABLE study_sessions ADD COLUMN chapter TEXT NOT NULL DEFAULT ''",
        "subchapter": "ALTER TABLE study_sessions ADD COLUMN subchapter TEXT NOT NULL DEFAULT ''",
        "session_type": "ALTER TABLE study_sessions ADD COLUMN session_type TEXT NOT NULL DEFAULT ''",
        "learned": "ALTER TABLE study_sessions ADD COLUMN learned TEXT NOT NULL DEFAULT ''",
        "review_requested": "ALTER TABLE study_sessions ADD COLUMN review_requested INTEGER NOT NULL DEFAULT 0",
    }

    for column_name, statement in desired_columns.items():
        if column_name not in existing_columns:
            cursor.execute(statement)


@dataclass
class QuestionDraft:
    topic: str
    question: str
    answer: str
    source_excerpt: str


class TextbookReference(BaseModel):
    title: str = Field(min_length=2)
    subject: str = Field(pattern="^(physics|linear_algebra)$")
    file_path: str


class StudySessionCreate(BaseModel):
    session_date: str
    subject: str = Field(pattern="^(physics|linear_algebra)$")
    topic: str = Field(min_length=2)
    chapter: str = ""
    subchapter: str = ""
    session_type: str = ""
    duration_minutes: int = Field(ge=1, le=600)
    score: float = Field(ge=0, le=100)
    wrong_topics: list[str] = Field(default_factory=list)
    learned: str = ""
    review_requested: bool = False
    notes: str = ""


class QuestionRequest(BaseModel):
    textbook_id: int
    topic: str = ""
    count: int = Field(default=5, ge=1, le=10)


class ReviewCompletion(BaseModel):
    quality: int = Field(ge=1, le=5)


class ScheduleRequest(BaseModel):
    focus_minutes: int = Field(default=25, ge=5, le=180)
    break_minutes: int = Field(default=5, ge=1, le=60)
    days: int = Field(default=7, ge=3, le=21)


def normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def extract_pdf_text(pdf_path: Path, max_pages: int = 30) -> tuple[str, int]:
    reader = PdfReader(str(pdf_path))
    pages_to_read = min(len(reader.pages), max_pages)
    chunks: list[str] = []

    for page in reader.pages[:pages_to_read]:
        page_text = page.extract_text() or ""
        cleaned = normalize_whitespace(page_text)
        if cleaned:
            chunks.append(cleaned)

    return "\n".join(chunks), len(reader.pages)


def split_into_sentences(text: str) -> list[str]:
    raw_sentences = re.split(r"(?<=[.!?])\s+", text)
    return [sentence.strip() for sentence in raw_sentences if len(sentence.strip()) > 60]


def infer_topic(sentence: str, fallback: str) -> str:
    words = re.findall(r"[A-Za-z][A-Za-z\-]{3,}", sentence)
    common = {
        "that",
        "with",
        "from",
        "this",
        "which",
        "when",
        "into",
        "their",
        "there",
        "these",
        "about",
        "have",
        "will",
        "your",
    }
    candidates = [word.lower() for word in words if word.lower() not in common]
    if not candidates:
        return fallback or "General review"
    counts = Counter(candidates)
    best = counts.most_common(2)
    topic_words = [item[0].capitalize() for item in best]
    return " / ".join(topic_words)


def generate_question_drafts(text: str, requested_topic: str, count: int) -> list[QuestionDraft]:
    sentences = split_into_sentences(text)
    if requested_topic:
        lowered_topic = requested_topic.lower()
        filtered = [sentence for sentence in sentences if lowered_topic in sentence.lower()]
        sentences = filtered or sentences

    drafts: list[QuestionDraft] = []
    seen_questions: set[tuple[str, str]] = set()

    for sentence in sentences:
        words = sentence.split()
        if len(words) < 12:
            continue

        topic = infer_topic(sentence, requested_topic or "General review")
        prompts = [
            f"In your own words, explain this idea about {topic.lower()}:",
            f"What is the key takeaway from this statement about {topic.lower()}?",
            f"How would you turn this statement about {topic.lower()} into a worked example?",
        ]
        answer = sentence
        excerpt = sentence[:260]

        for question in prompts:
            question_key = (question, excerpt)
            if question_key in seen_questions:
                continue
            drafts.append(
                QuestionDraft(
                    topic=topic,
                    question=question,
                    answer=answer,
                    source_excerpt=excerpt,
                )
            )
            seen_questions.add(question_key)
            if len(drafts) >= count:
                return drafts

    if not drafts:
        fallback_excerpt = text[:260] or "No readable text found in the selected textbook."
        drafts.append(
            QuestionDraft(
                topic=requested_topic or "General review",
                question="Summarize the main idea from this excerpt.",
                answer=fallback_excerpt,
                source_excerpt=fallback_excerpt,
            )
        )

    return drafts[:count]


def parse_json_list(raw_value: str) -> list[str]:
    if not raw_value:
        return []
    try:
        loaded = json.loads(raw_value)
        if isinstance(loaded, list):
            return [str(item).strip() for item in loaded if str(item).strip()]
    except json.JSONDecodeError:
        pass
    return []


def normalize_book_title(title: str) -> str:
    normalized = title.lower()
    if "physics for scientists and engineers" in normalized:
        return "Physics for Scientists and Engineers"
    if "linear algebra and its applications" in normalized:
        return "Linear Algebra and Its Applications"
    return title


def get_catalog_for_textbook(title: str) -> list[str]:
    return TEXTBOOK_CATALOGS.get(normalize_book_title(title), [])


def bootstrap_default_textbooks() -> None:
    connection = get_connection()
    cursor = connection.cursor()

    for ref in DEFAULT_TEXTBOOK_REFS:
        path = Path(ref["file_path"])
        if not path.exists():
            continue

        existing = cursor.execute(
            "SELECT id FROM textbooks WHERE file_path = ?",
            (str(path),),
        ).fetchone()
        if existing:
            continue

        try:
            extracted_text, page_count = extract_pdf_text(path)
        except Exception:
            continue

        cursor.execute(
            """
            INSERT INTO textbooks (title, subject, file_path, added_on, source_type, extracted_text, page_count)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ref["title"],
                ref["subject"],
                str(path),
                datetime.now().isoformat(timespec="seconds"),
                "reference",
                extracted_text,
                page_count,
            ),
        )

    connection.commit()
    connection.close()


def spaced_repetition_days(step: int, quality: int) -> int:
    if quality <= 2:
        return 1
    schedule = [1, 2, 4, 7, 14, 21]
    return schedule[min(step, len(schedule) - 1)]


def create_review_items(session_id: int, subject: str, wrong_topics: list[str]) -> None:
    if not wrong_topics:
        return

    today = date.today()
    now = datetime.now().isoformat(timespec="seconds")
    connection = get_connection()
    cursor = connection.cursor()

    for topic in wrong_topics:
        cleaned_topic = topic.strip()
        if not cleaned_topic:
            continue
        existing = cursor.execute(
            """
            SELECT id, mistake_count
            FROM review_items
            WHERE subject = ? AND LOWER(topic) = LOWER(?)
            ORDER BY updated_at DESC, id DESC
            LIMIT 1
            """,
            (subject, cleaned_topic),
        ).fetchone()
        if existing:
            cursor.execute(
                """
                UPDATE review_items
                SET source_session_id = ?,
                    mistake_count = ?,
                    repetition_step = 0,
                    last_quality = 2,
                    next_review_on = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    session_id,
                    existing["mistake_count"] + 1,
                    today.isoformat(),
                    now,
                    existing["id"],
                ),
            )
            continue

        cursor.execute(
            """
            INSERT INTO review_items (
                subject, topic, source_session_id, mistake_count, repetition_step,
                last_quality, next_review_on, last_reviewed_on, created_at, updated_at
            )
            VALUES (?, ?, ?, 1, 0, 2, ?, NULL, ?, ?)
            """,
            (subject, cleaned_topic, session_id, today.isoformat(), now, now),
        )

    connection.commit()
    connection.close()


def get_dashboard_payload() -> dict[str, Any]:
    connection = get_connection()
    cursor = connection.cursor()

    textbooks = cursor.execute(
        "SELECT id, title, subject, file_path, added_on, page_count FROM textbooks ORDER BY added_on DESC"
    ).fetchall()

    sessions = cursor.execute(
        "SELECT * FROM study_sessions ORDER BY session_date DESC, id DESC LIMIT 30"
    ).fetchall()

    progress_rows = cursor.execute(
        """
        SELECT session_date, SUM(duration_minutes) AS minutes, AVG(score) AS average_score
        FROM study_sessions
        WHERE session_date >= ?
        GROUP BY session_date
        ORDER BY session_date
        """,
        ((date.today() - timedelta(days=13)).isoformat(),),
    ).fetchall()

    subject_totals = cursor.execute(
        """
        SELECT subject,
               COUNT(*) AS session_count,
               COALESCE(SUM(duration_minutes), 0) AS total_minutes,
               ROUND(COALESCE(AVG(score), 0), 1) AS average_score
        FROM study_sessions
        GROUP BY subject
        """
    ).fetchall()

    due_reviews = cursor.execute(
        """
        SELECT id, subject, topic, next_review_on, mistake_count, repetition_step, last_quality
        FROM review_items
        WHERE next_review_on <= ?
        ORDER BY next_review_on, topic
        """,
        (date.today().isoformat(),),
    ).fetchall()

    topic_counter: Counter[str] = Counter()
    for row in sessions:
        for topic in parse_json_list(row["wrong_topics_json"]):
            topic_counter[f'{row["subject"]}: {topic}'] += 1

    connection.close()

    return {
        "textbooks": textbooks,
        "recent_sessions": sessions,
        "progress_by_day": progress_rows,
        "subject_totals": subject_totals,
        "due_reviews": due_reviews,
        "weak_topics": [
            {"label": label, "mistakes": mistakes}
            for label, mistakes in topic_counter.most_common(8)
        ],
    }


def get_subject_progress_map(connection: sqlite3.Connection) -> dict[str, int]:
    cursor = connection.cursor()
    rows = cursor.execute(
        """
        SELECT subject, COUNT(*) AS session_count
        FROM study_sessions
        GROUP BY subject
        """
    ).fetchall()
    return {row["subject"]: row["session_count"] for row in rows}


def build_schedule(focus_minutes: int, break_minutes: int, days: int) -> dict[str, Any]:
    connection = get_connection()
    cursor = connection.cursor()
    textbooks = cursor.execute(
        "SELECT id, title, subject FROM textbooks ORDER BY id"
    ).fetchall()
    due_reviews = cursor.execute(
        """
        SELECT subject, topic
        FROM review_items
        WHERE next_review_on <= ?
        ORDER BY next_review_on, topic
        """,
        (date.today().isoformat(),),
    ).fetchall()
    session_counts = get_subject_progress_map(connection)
    connection.close()

    recognized_books = []
    chapter_positions: dict[str, int] = {}
    for book in textbooks:
        catalog = get_catalog_for_textbook(book["title"])
        if not catalog:
            continue
        recognized_books.append(
            {
                "id": book["id"],
                "title": normalize_book_title(book["title"]),
                "subject": book["subject"],
                "chapters": catalog,
            }
        )
        chapter_positions[book["subject"]] = min(
            session_counts.get(book["subject"], 0) // 2,
            max(len(catalog) - 1, 0),
        )

    grouped_reviews: dict[str, list[str]] = defaultdict(list)
    for item in due_reviews:
        grouped_reviews[item["subject"]].append(item["topic"])

    plan_days = []
    for offset in range(days):
        day = date.today() + timedelta(days=offset)
        blocks = []

        for book in recognized_books:
            catalog = book["chapters"]
            subject = book["subject"]
            chapter_index = min(chapter_positions.get(subject, 0) + (offset // 2), len(catalog) - 1)
            chapter_title = catalog[chapter_index]
            review_topics = grouped_reviews.get(subject, [])

            blocks.append(
                {
                    "subject": subject,
                    "book_title": book["title"],
                    "chapter": chapter_title,
                    "pomodoros": 2 if offset % 2 == 0 else 1,
                    "focus_minutes": focus_minutes,
                    "break_minutes": break_minutes,
                    "review_topics": review_topics[:3],
                    "goal": (
                        f"Read examples and work problems from {chapter_title}."
                        if not review_topics
                        else f"Study {chapter_title} and revisit {', '.join(review_topics[:2])}."
                    ),
                }
            )

        plan_days.append(
            {
                "date": day.isoformat(),
                "label": day.strftime("%a %b %d"),
                "blocks": blocks,
            }
        )

    return {
        "focus_minutes": focus_minutes,
        "break_minutes": break_minutes,
        "days": plan_days,
        "books": [
            {
                "title": book["title"],
                "subject": book["subject"],
                "chapter_count": len(book["chapters"]),
            }
            for book in recognized_books
        ],
    }


@app.on_event("startup")
def startup_event() -> None:
    init_db()
    bootstrap_default_textbooks()


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/dashboard")
def dashboard() -> dict[str, Any]:
    return get_dashboard_payload()


@app.get("/api/health")
def health() -> dict[str, Any]:
    connection = get_connection()
    cursor = connection.cursor()
    textbook_count = cursor.execute("SELECT COUNT(*) AS count FROM textbooks").fetchone()["count"]
    session_count = cursor.execute("SELECT COUNT(*) AS count FROM study_sessions").fetchone()["count"]
    review_count = cursor.execute("SELECT COUNT(*) AS count FROM review_items").fetchone()["count"]
    connection.close()
    return {
        "status": "ok",
        "database": str(DB_PATH),
        "textbook_count": textbook_count,
        "session_count": session_count,
        "review_count": review_count,
    }


@app.post("/api/schedule")
def schedule(payload: ScheduleRequest) -> dict[str, Any]:
    return build_schedule(
        focus_minutes=payload.focus_minutes,
        break_minutes=payload.break_minutes,
        days=payload.days,
    )


@app.post("/api/textbooks/reference")
def add_textbook_reference(payload: TextbookReference) -> dict[str, Any]:
    pdf_path = Path(payload.file_path).expanduser()
    if not pdf_path.exists() or pdf_path.suffix.lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Please provide a valid PDF path.")

    connection = get_connection()
    cursor = connection.cursor()
    existing = cursor.execute(
        "SELECT id, page_count FROM textbooks WHERE file_path = ?",
        (str(pdf_path),),
    ).fetchone()
    if existing:
        connection.close()
        return {
            "message": "Textbook already registered.",
            "textbook_id": existing["id"],
            "page_count": existing["page_count"],
        }

    try:
        extracted_text, page_count = extract_pdf_text(pdf_path)
    except Exception as exc:  # pragma: no cover - defensive error handling for PDFs
        connection.close()
        raise HTTPException(status_code=400, detail=f"Could not read PDF: {exc}") from exc

    cursor.execute(
        """
        INSERT INTO textbooks (title, subject, file_path, added_on, source_type, extracted_text, page_count)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            payload.title,
            payload.subject,
            str(pdf_path),
            datetime.now().isoformat(timespec="seconds"),
            "reference",
            extracted_text,
            page_count,
        ),
    )
    textbook_id = cursor.lastrowid
    connection.commit()
    connection.close()

    return {
        "message": "Textbook added successfully.",
        "textbook_id": textbook_id,
        "page_count": page_count,
    }


@app.post("/api/textbooks/upload")
async def upload_textbook(
    title: str = Form(...),
    subject: str = Form(...),
    file: UploadFile = File(...),
) -> dict[str, Any]:
    if subject not in {"physics", "linear_algebra"}:
        raise HTTPException(status_code=400, detail="Subject must be physics or linear_algebra.")

    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Please upload a PDF file.")

    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", file.filename)
    destination = UPLOAD_DIR / f"{int(datetime.now().timestamp())}_{safe_name}"
    destination.write_bytes(await file.read())

    try:
        extracted_text, page_count = extract_pdf_text(destination)
    except Exception as exc:  # pragma: no cover
        destination.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Could not read uploaded PDF: {exc}") from exc

    connection = get_connection()
    cursor = connection.cursor()
    cursor.execute(
        """
        INSERT INTO textbooks (title, subject, file_path, added_on, source_type, extracted_text, page_count)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            title,
            subject,
            str(destination),
            datetime.now().isoformat(timespec="seconds"),
            "upload",
            extracted_text,
            page_count,
        ),
    )
    textbook_id = cursor.lastrowid
    connection.commit()
    connection.close()

    return {
        "message": "Textbook uploaded successfully.",
        "textbook_id": textbook_id,
        "stored_path": str(destination),
        "page_count": page_count,
    }


@app.post("/api/questions/generate")
def generate_questions(payload: QuestionRequest) -> dict[str, Any]:
    connection = get_connection()
    cursor = connection.cursor()
    textbook = cursor.execute(
        "SELECT id, extracted_text FROM textbooks WHERE id = ?",
        (payload.textbook_id,),
    ).fetchone()

    if not textbook:
        connection.close()
        raise HTTPException(status_code=404, detail="Textbook not found.")

    drafts = generate_question_drafts(
        text=textbook["extracted_text"],
        requested_topic=payload.topic.strip(),
        count=payload.count,
    )

    created_at = datetime.now().isoformat(timespec="seconds")
    saved_questions = []
    for draft in drafts:
        cursor.execute(
            """
            INSERT INTO practice_questions (textbook_id, topic, question, answer, source_excerpt, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                payload.textbook_id,
                draft.topic,
                draft.question,
                draft.answer,
                draft.source_excerpt,
                created_at,
            ),
        )
        saved_questions.append(
            {
                "id": cursor.lastrowid,
                "topic": draft.topic,
                "question": draft.question,
                "answer": draft.answer,
                "source_excerpt": draft.source_excerpt,
            }
        )

    connection.commit()
    connection.close()
    return {"questions": saved_questions}


@app.post("/api/sessions")
def create_session(payload: StudySessionCreate) -> dict[str, Any]:
    try:
        session_day = date.fromisoformat(payload.session_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Use YYYY-MM-DD for the session date.") from exc

    wrong_topics = [topic.strip() for topic in payload.wrong_topics if topic.strip()]
    connection = get_connection()
    cursor = connection.cursor()
    cursor.execute(
        """
        INSERT INTO study_sessions (
            session_date, subject, topic, chapter, subchapter, session_type,
            duration_minutes, score, wrong_topics_json, learned, review_requested, notes
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            session_day.isoformat(),
            payload.subject,
            payload.topic,
            payload.chapter.strip(),
            payload.subchapter.strip(),
            payload.session_type.strip(),
            payload.duration_minutes,
            payload.score,
            json.dumps(wrong_topics),
            payload.learned.strip(),
            int(payload.review_requested),
            payload.notes.strip(),
        ),
    )
    session_id = cursor.lastrowid
    connection.commit()
    connection.close()

    create_review_items(session_id, payload.subject, wrong_topics)

    return {"message": "Study session saved.", "session_id": session_id}


@app.get("/api/review/today")
def todays_review() -> dict[str, Any]:
    connection = get_connection()
    cursor = connection.cursor()
    due_items = cursor.execute(
        """
        SELECT id, subject, topic, next_review_on, mistake_count, repetition_step, last_quality
        FROM review_items
        WHERE next_review_on <= ?
        ORDER BY next_review_on, updated_at
        """,
        (date.today().isoformat(),),
    ).fetchall()
    connection.close()

    summary_lines = []
    grouped: dict[str, list[str]] = defaultdict(list)
    for item in due_items:
        grouped[item["subject"]].append(item["topic"])

    for subject, topics in grouped.items():
        readable_subject = subject.replace("_", " ").title()
        summary_lines.append(f"{readable_subject}: review {', '.join(topics[:5])}")

    return {
        "date": date.today().isoformat(),
        "count": len(due_items),
        "summary": " | ".join(summary_lines) if summary_lines else "No overdue reviews today.",
        "items": due_items,
    }


@app.post("/api/review/{review_id}/complete")
def complete_review(review_id: int, payload: ReviewCompletion) -> dict[str, Any]:
    connection = get_connection()
    cursor = connection.cursor()
    review_item = cursor.execute(
        "SELECT * FROM review_items WHERE id = ?",
        (review_id,),
    ).fetchone()

    if not review_item:
        connection.close()
        raise HTTPException(status_code=404, detail="Review item not found.")

    next_step = 0 if payload.quality <= 2 else review_item["repetition_step"] + 1
    review_days = spaced_repetition_days(next_step, payload.quality)
    next_review_on = date.today() + timedelta(days=review_days)

    cursor.execute(
        """
        UPDATE review_items
        SET repetition_step = ?, last_quality = ?, last_reviewed_on = ?, next_review_on = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            next_step,
            payload.quality,
            date.today().isoformat(),
            next_review_on.isoformat(),
            datetime.now().isoformat(timespec="seconds"),
            review_id,
        ),
    )
    connection.commit()
    connection.close()

    return {
        "message": "Review updated.",
        "next_review_on": next_review_on.isoformat(),
        "repetition_step": next_step,
    }
