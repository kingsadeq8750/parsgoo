import re

PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
ENGLISH_DIGITS = "0123456789"

def normalize_persian(text: str) -> str:
    if not text:
        return ""
    text = text.replace("ي", "ی").replace("ك", "ک")
    text = re.sub(r"ـ+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = text.translate(str.maketrans(PERSIAN_DIGITS, ENGLISH_DIGITS))
    return text
