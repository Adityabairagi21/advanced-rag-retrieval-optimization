"""Automatic judges for the things that cannot be counted.

faithfulness       a small language inference model, which is not the model that writes the answers, decides if the cited passages prove a sentence
context relevance  the language model marks which retrieved passages help to answer the question
answer relevance   the language model decides if the reply addresses the question

Judges make mistakes. `known_pairs` measures the first one on statements that are known to be true or false.
"""
import json
from pathlib import Path

from ..chunking import split_sentences
from ..embeddings import load_model
from ..errors import LLMError
from ..generation import checks
from ..generation.answer import REMOVED_PART
from ..retrieval.keyword import tokenize

MODEL = "cross-encoder/nli-deberta-v3-xsmall"
ENTAILMENT = 1  # position of "entailment" in the output of this model

CONTEXT = """Question: {question}

{passages}

Which of these passages contain information that answers the question or a part of it? Being about the same topic is not enough.
Return their numbers. Return an empty list if there are none."""
CONTEXT_SCHEMA = {"type": "object", "required": ["numbers"], "properties": {"numbers": {"type": "array", "items": {"type": "integer"}}}}
RELEVANCE = """Question: {question}
Reply: {answer}

Does the reply address what was asked? Judge only if it is on the point, not if it is true.
"full": it addresses the whole question. "part": it addresses only a part, or has much unrelated text. "none": it does not address the question."""
RELEVANCE_SCHEMA = {"type": "object", "required": ["verdict"], "properties": {"verdict": {"type": "string", "enum": ["full", "part", "none"]}}}

KNOWN = [
    ("Employee_Handbook.pdf", "A permanent employee receives 21 days of paid annual leave in a calendar year.", "A permanent employee receives 25 days of paid annual leave in a calendar year."),
    ("AquaSense_300_Manual.pdf", "Error code E07 means there is no network connection.", "Error code E07 means the battery is low."),
    ("Solar_Pilot_Report.docx", "The solar pilot produced 171,400 kWh in twelve months.", "The solar pilot produced 117,400 kWh in twelve months."),
    ("HR_Policy_2026.pdf", "Paternity leave is 15 working days at full pay.", "Paternity leave is 26 weeks at full pay."),
    ("Vendor_Meeting_Notes.txt", "Kaveri Components offers a discount of 4 percent on orders above 10,000 pieces.", "Kaveri Components offers a discount of 4 percent on every order."),
    ("Travel_Expense_Guide.txt", "An expense claim of Rs 80,000 needs the approval of the Finance Director.", "An expense claim of Rs 80,000 needs the approval of the HR manager."),
    ("Plant_Operations_Guide.txt", "The assembly point is at the east gate.", "The assembly point is at the canteen."),
    ("FlowMeter_F40_Manual.pdf", "The FlowMeter F40 has a warranty of 36 months.", "The FlowMeter F40 has a warranty of 24 months."),
    ("Price_List_2026.xlsx", "The FlowMeter F20 costs Rs 6,900.", "The FlowMeter F20 costs Rs 48,500."),
    ("Branch_Offices.csv", "The Kochi branch was opened in 2015.", "The Kochi branch was opened in 2021."),
    ("Support_FAQ.html", "Unused products can be returned within 30 days.", "Used products can be returned within 30 days."),
    ("Onboarding_Guide.md", "The safety training takes 3 hours.", "The safety training takes 10 days."),
]


def title_of(filename, section=""):
    return f"{Path(filename).stem.replace('_', ' ')}: {section}".rstrip(": ")


class Judge:
    def __init__(self, llm):
        self.llm, self.model = llm, load_model("CrossEncoder", MODEL, "cpu")

    def entails(self, passages, statement):
        """passages: [(title, text)]. Compares the statement with the closest sentences and their neighbours."""
        words = set(tokenize(statement))
        places = [(title, parts, i) for title, text in passages for parts in [split_sentences(text)] for i in range(len(parts))]
        places.sort(key=lambda place: -len(words & set(tokenize(place[1][place[2]]))))
        premises = [f"{title}. {' '.join(parts[max(0, i - a):i + b])}" for title, parts, i in places[:3] for a, b in ((0, 1), (1, 1), (0, 2), (2, 2))]
        if not premises:
            return False
        scores = self.model.predict([(p, statement) for p in dict.fromkeys(premises)], apply_softmax=True, show_progress_bar=False)
        return bool(scores[:, ENTAILMENT].max() >= 0.5)

    def faithfulness(self, answer):
        """Share of the cited sentences that the cited passages prove, and the verdict for each sentence."""
        passages = {c["number"]: (title_of(c["filename"], c["section"]), c["context"]) for c in answer.citations}
        verdicts = []
        for sentence in checks.answer_sentences(answer.text.replace(REMOVED_PART, "")):
            numbers = checks.cited_numbers(sentence)
            statement = checks.MARKER.sub("", sentence).replace("**", "").strip(" -*")
            if numbers and not checks.says_missing(sentence):
                verdicts.append([statement, self.entails([passages[n] for n in numbers], statement)])
        return (sum(v for _, v in verdicts) / len(verdicts) if verdicts else None), verdicts

    def _ask(self, prompt, schema):
        try:
            return json.loads(self.llm.complete([{"role": "user", "content": prompt}], 60, schema))
        except (LLMError, ValueError):
            return None

    def context_relevance(self, question, hits):
        """Share of the retrieved passages that help."""
        if not hits:
            return None
        passages = "\n\n".join(f"Passage {n} ({title_of(h.chunk.filename, h.chunk.section)}):\n{h.context}" for n, h in enumerate(hits, 1))
        reply = self._ask(CONTEXT.format(question=question, passages=passages), CONTEXT_SCHEMA)
        return None if reply is None else len({n for n in reply["numbers"] if 1 <= n <= len(hits)}) / len(hits)

    def answer_relevance(self, question, answer):
        reply = self._ask(RELEVANCE.format(question=question, answer=checks.MARKER.sub("", answer)), RELEVANCE_SCHEMA)
        return None if reply is None else {"full": 1.0, "part": 0.5, "none": 0.0}[reply["verdict"]]

    def known_pairs(self, chunks):
        """How often the language inference model is right."""
        true = false = 0
        for filename, good, bad in KNOWN:
            passages = [(title_of(filename, c.section), c.text) for c in chunks if c.filename == filename]
            true += self.entails(passages, good)
            false += not self.entails(passages, bad)
        return {"model": MODEL, "pairs": len(KNOWN), "true_accepted": true, "false_rejected": false}
