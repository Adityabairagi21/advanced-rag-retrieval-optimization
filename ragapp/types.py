"""Data passed between the stages of the pipeline."""
from dataclasses import dataclass, field


@dataclass
class Segment:
    """A piece of a document with an exact place: a page, a slide, a section, or a range of rows."""

    text: str
    page: int | None = None
    section: str = ""
    kind: str = "text"  # text, table or ocr


@dataclass
class Extraction:
    file_type: str
    segments: list[Segment]
    pages: int | None = None
    title: str = ""
    author: str = ""
    date: str = ""  # YYYY-MM-DD, from the file's own metadata
    warnings: list[str] = field(default_factory=list)


@dataclass
class Chunk:
    document_id: str
    index: int
    text: str
    page: int | None = None
    section: str = ""
    kind: str = "text"
    filename: str = ""
    file_type: str = ""
    title: str = ""
    author: str = ""
    date: str = ""
    uploaded: str = ""

    @property
    def id(self):
        return f"{self.document_id}:{self.index}"

    @property
    def location(self):
        place = []
        if self.page:
            place.append(f"{'Slide' if self.file_type in ('pptx', 'ppt') else 'Page'} {self.page}")
        if self.section:
            place.append(self.section)
        return ", ".join(place) or f"Part {self.index + 1}"

    @property
    def header(self):
        """Where the chunk comes from, in words. Contextual retrieval adds this line to the text it indexes."""
        name = self.filename.rsplit(".", 1)[0].replace("_", " ").replace("-", " ")
        parts = [name, self.title if self.title.lower() not in name.lower() else "", self.section]
        return " > ".join(p for p in parts if p)


@dataclass
class Hit:
    """A chunk in a result list, with everything the search knows about it."""

    chunk: Chunk
    similarity: float | None = None
    dense_rank: int | None = None
    keyword_score: float | None = None
    keyword_rank: int | None = None
    fusion_score: float | None = None
    rank_before: int | None = None
    rerank_score: float | None = None
    context: str = ""

    def as_dict(self):
        c = self.chunk
        return {"chunk_id": c.id, "document_id": c.document_id, "filename": c.filename, "page": c.page, "section": c.section,
                "location": c.location, "text": c.text, "context": self.context or c.text, "similarity": self.similarity,
                "dense_rank": self.dense_rank, "keyword_score": self.keyword_score, "keyword_rank": self.keyword_rank,
                "fusion_score": self.fusion_score, "rank_before": self.rank_before, "rerank_score": self.rerank_score}


@dataclass
class Retrieval:
    system: str
    question: str
    hits: list[Hit]  # the final passages, best first
    candidates: list[Hit] = field(default_factory=list)  # every candidate, in the final order
    queries: list[str] = field(default_factory=list)
    kind: str = "simple"
    steps: dict = field(default_factory=dict)  # seconds for each step
    notes: list[str] = field(default_factory=list)

    @property
    def seconds(self):
        return sum(self.steps.values())
