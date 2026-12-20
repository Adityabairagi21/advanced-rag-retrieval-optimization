"""Text recognition with Tesseract. PyMuPDF contains the engine, so only the language file is needed."""
from pathlib import Path

URL = "https://github.com/tesseract-ocr/tessdata_fast/raw/main/{}.traineddata"


def missing_languages(config):
    return [name for name in config.ocr_language.split("+") if not (Path(config.tessdata) / f"{name}.traineddata").is_file()]


def available(config):
    """Return (ready, explanation)."""
    if not config.ocr:
        return False, "Text recognition is switched off."
    missing = missing_languages(config)
    if missing:
        return False, f"The language file for text recognition is missing ({', '.join(missing)}). Run: python -m ragapp.documents.ocr"
    return True, "Ready"


def read_page(page, config):
    """Recognise the text of one PDF page."""
    textpage = page.get_textpage_ocr(language=config.ocr_language, dpi=config.ocr_dpi, full=True, tessdata=config.tessdata)
    return page.get_text("text", textpage=textpage, sort=True)


def download(config):
    import requests

    for name in missing_languages(config):
        print(f"Downloading {name}.traineddata")
        response = requests.get(URL.format(name), timeout=300)
        response.raise_for_status()
        Path(config.tessdata).mkdir(parents=True, exist_ok=True)
        (Path(config.tessdata) / f"{name}.traineddata").write_bytes(response.content)


if __name__ == "__main__":
    from ..config import Config

    download(Config.from_env())
    print(available(Config.from_env())[1])
