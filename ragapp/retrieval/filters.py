"""Metadata filters. All given rules must be true at the same time."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Filters:
    documents: tuple = ()  # document ids
    types: tuple = ()
    page_from: int | None = None
    page_to: int | None = None
    section: str = ""
    author: str = ""
    date_from: str = ""  # YYYY-MM-DD, the date of the document
    date_to: str = ""

    def __bool__(self):
        return self != Filters()

    def matches(self, chunk):
        return ((not self.documents or chunk.document_id in self.documents)
                and (not self.types or chunk.file_type in self.types)
                and (self.page_from is None or (chunk.page or 0) >= self.page_from)
                and (self.page_to is None or 0 < (chunk.page or 0) <= self.page_to)
                and (not self.section or self.section.lower() in chunk.section.lower())
                and (not self.author or self.author.lower() in chunk.author.lower())
                and (not self.date_from or chunk.date >= self.date_from)
                and (not self.date_to or bool(chunk.date) and chunk.date <= self.date_to))

    def where(self, chunks):
        """The same rules for ChromaDB. Returns None for no filter. Chroma cannot search inside text fields, so those are looked up first."""
        rules = []
        if self.documents:
            rules.append({"document_id": {"$in": list(self.documents)}})
        if self.types:
            rules.append({"file_type": {"$in": list(self.types)}})
        if self.page_from is not None:
            rules.append({"page": {"$gte": self.page_from}})
        if self.page_to is not None:
            rules += [{"page": {"$lte": self.page_to}}, {"page": {"$gt": 0}}]
        for field in ("section", "author"):
            if wanted := getattr(self, field).lower():
                rules.append({field: {"$in": sorted({getattr(c, field) for c in chunks if wanted in getattr(c, field).lower()}) or ["\0"]}})
        if self.date_from:
            rules.append({"day": {"$gte": int(self.date_from.replace("-", ""))}})
        if self.date_to:
            rules += [{"day": {"$lte": int(self.date_to.replace("-", ""))}}, {"day": {"$gt": 0}}]
        return None if not rules else rules[0] if len(rules) == 1 else {"$and": rules}
