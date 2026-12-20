"""Two systems that search the same chunks: "baseline" and "advanced"."""
from . import advanced, baseline
from .filters import Filters

SYSTEMS = ("baseline", "advanced")


def retrieve(system, config, question, filters=None, llm=None):
    if system == "baseline":
        return baseline.retrieve(config, question, filters)
    return advanced.retrieve(config, question, filters, llm)


__all__ = ["SYSTEMS", "Filters", "retrieve"]
