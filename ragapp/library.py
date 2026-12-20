"""The document library, the log of questions and the history of experiments, in one SQLite file."""
import hashlib
import json
import logging
import sqlite3
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from .chunking import chunk_segments
from .documents.readers import extract
from .embeddings import get_embedder
from .errors import DocumentError, RagError
from .vector_store import get_store

logger = logging.getLogger(__name__)
SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY, name TEXT, type TEXT, size INTEGER, sha TEXT, status TEXT, message TEXT, pages INTEGER,
  chunks INTEGER, title TEXT, author TEXT, date TEXT, uploaded TEXT, seconds REAL);
CREATE TABLE IF NOT EXISTS questions (id INTEGER PRIMARY KEY, asked TEXT, system TEXT, question TEXT, status TEXT, passages INTEGER, retrieval REAL,
  total REAL, documents TEXT);
CREATE TABLE IF NOT EXISTS experiments (id INTEGER PRIMARY KEY, created TEXT, name TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT);
"""


def contextual_text(chunk):
    """The text that contextual retrieval embeds and searches. The stored chunk itself does not change."""
    return f"{chunk.header}\n{chunk.text}" if chunk.header else chunk.text


class Library:
    def __init__(self, config):
        self.config = config
        self.files = Path(config.storage) / "files"
        self.files.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(Path(config.storage) / "library.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        # Work that was cut off by closing the program.
        self._run("UPDATE documents SET status='failed', message='Processing was interrupted. Process the file again.' WHERE status='processing'")

    def _run(self, sql, *values):
        with self.lock, self.db:
            return self.db.execute(sql, values).fetchall()

    # ------------------------------------------------------------ documents

    def documents(self):
        return [dict(row) for row in self._run("SELECT * FROM documents ORDER BY uploaded DESC, name")]

    def document(self, document_id):
        rows = self._run("SELECT * FROM documents WHERE id=?", document_id)
        return dict(rows[0]) if rows else None

    def path(self, document_id):
        return self.files / f"{document_id}.bin"

    def add(self, name, data, progress=None):
        """Store and index one file. Returns (document, is_new). A problem is written in the document, never lost."""
        name = Path(name.replace("\\", "/")).name[:200] or "file"
        sha = hashlib.sha256(data).hexdigest()
        same = self._run("SELECT * FROM documents WHERE sha=? ORDER BY status='ready' DESC", sha)
        if same and same[0]["status"] in ("ready", "processing"):
            return dict(same[0]), False
        document_id = same[0]["id"] if same else uuid.uuid4().hex[:12]
        self._run("INSERT OR REPLACE INTO documents VALUES (?,?,?,?,?,'processing','',NULL,0,'','','',?,0)", document_id, name,
                  name.rsplit(".", 1)[-1].lower(), len(data), sha, datetime.now().isoformat(timespec="seconds"))
        self.path(document_id).write_bytes(data)
        return self.process(document_id, progress), True

    def process(self, document_id, progress=None):
        """Read, split, embed and store a document that is already in the library."""
        document, started = self.document(document_id), time.perf_counter()
        say = progress or (lambda share, text: None)
        self._run("UPDATE documents SET status='processing', message='' WHERE id=?", document_id)
        store = get_store(self.config)
        try:
            say(0.02, "Reading the file")
            found = extract(document["name"], self.path(document_id).read_bytes(), self.config,
                            lambda done, total: say(0.02 + 0.48 * done / total, f"Reading part {done} of {total}"))
            embedder = get_embedder(self.config)
            chunks = chunk_segments(found.segments, document_id, self.config.chunk_size, self.config.chunk_overlap, embedder.count_tokens,
                                    filename=document["name"], file_type=found.file_type, title=found.title, author=found.author, date=found.date,
                                    uploaded=document["uploaded"])
            text = f"Indexing {len(chunks)} chunks"
            say(0.55, text)
            plain = embedder.encode([c.text for c in chunks], lambda a, b: say(0.55 + 0.2 * a / b, text))
            context = embedder.encode([contextual_text(c) for c in chunks], lambda a, b: say(0.75 + 0.2 * a / b, text))
            store.add(chunks, {"baseline": plain, "contextual": context})
        except Exception as error:
            store.delete(document_id)
            known = isinstance(error, RagError)
            if not known:
                logger.exception("Processing failed")
            self._run("UPDATE documents SET status='failed', message=?, chunks=0 WHERE id=?",
                      str(error) if known else f"The file could not be processed ({type(error).__name__}).", document_id)
            return self.document(document_id)
        self._run("UPDATE documents SET status='ready', message=?, type=?, pages=?, chunks=?, title=?, author=?, date=?, seconds=? WHERE id=?",
                  " ".join(found.warnings), found.file_type, found.pages, len(chunks), found.title, found.author, found.date,
                  time.perf_counter() - started, document_id)
        say(1.0, "Ready")
        return self.document(document_id)

    def delete(self, document_id):
        if not self.document(document_id):
            raise DocumentError("This document does not exist any more.")
        get_store(self.config).delete(document_id)
        self.path(document_id).unlink(missing_ok=True)
        self._run("DELETE FROM documents WHERE id=?", document_id)

    # ------------------------------------------------------------ log, experiments, settings

    def log(self, system, answer):
        r = answer.retrieval
        self._run("INSERT INTO questions (asked, system, question, status, passages, retrieval, total, documents) VALUES (?,?,?,?,?,?,?,?)",
                  datetime.now().isoformat(timespec="seconds"), system, answer.question, answer.status, len(r.hits) if r else 0, r.seconds if r else 0,
                  answer.total_seconds, json.dumps(list(dict.fromkeys(c["filename"] for c in answer.citations))))

    def questions(self):
        return [dict(row) for row in self._run("SELECT * FROM questions ORDER BY id DESC")]

    def save_experiment(self, name, result):
        self._run("INSERT INTO experiments (created, name, result) VALUES (?,?,?)", result["created"], name, json.dumps(result))

    def experiments(self):
        return [{**json.loads(r["result"]), "id": r["id"], "name": r["name"]} for r in self._run("SELECT * FROM experiments ORDER BY id DESC")]

    def settings(self):
        return {r["name"]: json.loads(r["value"]) for r in self._run("SELECT * FROM settings")}

    def save_settings(self, values):
        with self.lock, self.db:
            self.db.execute("DELETE FROM settings")
            self.db.executemany("INSERT INTO settings VALUES (?, ?)", [(k, json.dumps(v)) for k, v in values.items()])
