"""Every page of the application, without a browser. Ollama is switched off, which the pages must survive."""
import pytest
from streamlit.testing.v1 import AppTest

from ragapp.config import BASE, Config
from ragapp.library import Library

PAGES = ["page_chat", "page_documents", "page_inspector", "page_experiments", "page_dashboard", "page_settings"]


def page(name):
    return AppTest.from_string(f"from ui import {name}\n{name}.show()", default_timeout=60)


@pytest.fixture
def storage(tmp_path, monkeypatch):
    import streamlit as st

    monkeypatch.setenv("RAG_STORAGE", str(tmp_path / "storage"))
    monkeypatch.setenv("RAG_OLLAMA_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("RAG_QUERY_MODE", "off")
    st.cache_resource.clear()
    st.cache_data.clear()
    yield Config.from_env()
    st.cache_resource.clear()


@pytest.fixture
def filled(storage):
    library = Library(storage)
    for name in ("FlowMeter_F40_Manual.pdf", "Onboarding_Guide.md"):
        library.add(name, (BASE / "data" / "sample_documents" / name).read_bytes())
    library.add("bad.pdf", b"nothing")
    return library


@pytest.mark.parametrize("name", PAGES)
def test_pages_without_documents(storage, name):
    assert not page(name).run().exception


@pytest.mark.parametrize("name", PAGES)
def test_pages_with_documents(filled, name):
    assert not page(name).run().exception


def test_whole_app_starts(filled):
    at = AppTest.from_file(str(BASE / "app.py"), default_timeout=60).run()
    assert not at.exception and any("2 documents ready" in c.value for c in at.caption)


def test_chat_shows_the_passages_when_ollama_is_off(filled):
    at = page("page_chat").run()
    at.chat_input[0].set_value("How long is the warranty of the FlowMeter F40?").run()
    assert not at.exception and any("Ollama is not running" in e.value for e in at.error)
    assert len(filled.questions()) == 1


def test_failed_documents_show_their_reason(filled):
    assert any("damaged" in c.value for c in page("page_documents").run().caption)


def test_inspector_search(filled):
    at = page("page_inspector").run()
    at.text_input[0].set_value("How long is the warranty?")
    at.button[0].click().run()
    assert not at.exception and len(at.dataframe[0].value) >= 8


def test_settings_are_saved_and_reset(filled):
    at = page("page_settings").run()
    next(s for s in at.slider if "Passages" in s.label).set_value(8)
    next(b for b in at.button if b.label == "Save").click().run()
    assert not at.exception and filled.settings()["top_k"] == 8
    next(b for b in at.button if b.label == "Back to the defaults").click().run()
    assert filled.settings() == {}
