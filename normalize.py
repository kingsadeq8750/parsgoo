import re

PERSIAN_DIGITS = '۰۱۲۳۴۵۶۷۸۹'
ENGLISH_DIGITS = '0123456789'
ARABIC_DIGITS = '٠١٢٣٤٥٦٧٨٩'

ONES = ['', 'یک', 'دو', 'سه', 'چهار', 'پنج', 'شش', 'هفت', 'هشت', 'نه']
TEENS = ['ده', 'یازده', 'دوازده', 'سیزده', 'چهارده', 'پانزده', 'شانزده', 'هفده', 'هجده', 'نوزده']
TENS = ['', '', 'بیست', 'سی', 'چهل', 'پنجاه', 'شصت', 'هفتاد', 'هشتاد', 'نود']
HUNDREDS = ['', 'صد', 'دویست', 'سیصد', 'چهارصد', 'پانصد', 'ششصد', 'هفتصد', 'هشتصد', 'نهصد']


def _three_digits(n: int) -> str:
    if n == 0:
        return 'صفر'
    parts = []
    h, r = divmod(n, 100)
    if h > 0:
        parts.append(HUNDREDS[h])
    if r > 0:
        if r < 10:
            parts.append(ONES[r])
        elif r < 20:
            parts.append(TEENS[r - 10])
        else:
            t, o = divmod(r, 10)
            parts.append(TENS[t])
            if o > 0:
                parts.append(ONES[o])
    return ' و '.join(parts)


def number_to_words(n: int) -> str:
    if n == 0:
        return 'صفر'
    if n < 0:
        return 'منفی ' + number_to_words(-n)
    groups = []
    i = 0
    while n > 0 and i < 4:
        group = n % 1000
        if group > 0:
            if i == 0:
                groups.append(_three_digits(group))
            elif i == 1:
                groups.append('هزار' if group == 1 else _three_digits(group) + ' هزار')
            elif i == 2:
                groups.append('یک میلیون' if group == 1 else _three_digits(group) + ' میلیون')
            elif i == 3:
                groups.append('یک میلیارد' if group == 1 else _three_digits(group) + ' میلیارد')
        n //= 1000
        i += 1
    return ' و '.join(reversed(groups))


def _digit_by_digit(s: str) -> str:
    return ' '.join('صفر' if d == '0' else ONES[int(d)] for d in s)


def _number_str_to_words(s: str) -> str:
    if '.' in s:
        int_part, dec_part = s.split('.', 1)
        int_w = number_to_words(int(int_part)) if int_part else 'صفر'
        dec_w = _digit_by_digit(dec_part)
        return int_w + ' ممیز ' + dec_w
    if len(s) >= 10 and s.startswith('0'):
        return _digit_by_digit(s)
    try:
        return number_to_words(int(s))
    except ValueError:
        return s


def normalize_persian(text: str) -> str:
    if not text:
        return ''
    text = text.replace('ي', 'ی').replace('ك', 'ک').replace('ة', 'ه')
    text = text.translate(str.maketrans(ARABIC_DIGITS, PERSIAN_DIGITS))
    text = text.translate(str.maketrans(PERSIAN_DIGITS, ENGLISH_DIGITS))
    text = re.sub(r'ـ+', '', text)

    while True:
        new_text = re.sub(r'(\d)[٬,](\d{3})(?!\d)', r'\1\2', text)
        if new_text == text:
            break
        text = new_text

    text = re.sub(r'(\d+(?:\.\d+)?)\s*[%٪]', lambda m: _number_str_to_words(m.group(1)) + ' درصد', text)
    text = re.sub(r'\d+(?:\.\d+)?', lambda m: _number_str_to_words(m.group(0)), text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


# ============================================================
# 🎤 تکنیک مکث (Pause Technique) برای Edge TTS
# ============================================================
# قوانین مکث (تقریبی روی Edge TTS):
#   [متن] یا (متن)  → مکث کوتاه (~0.25s) با ویرگول فارسی
#   {متن}           → مکث متوسط (~0.5s) با نقطه
#   — یا –          → مکث متوسط (~0.5s)
#   ... (سه‌نقطه)   → مکث بلند (~0.7s)
#   .... (چهار+)    → مکث خیلی بلند (~1.5s)
#   | (لوله)        → مکث کوتاه
#   / بین کلمات     → مکث کوتاه (نه در URL/مسیر)
# ============================================================

def apply_pauses(text: str) -> str:
    import re as _re

    # ۱. براکت‌ها → مکث کوتاه
    text = _re.sub(r'\[[^\]]*\]', ' ، ', text)
    text = _re.sub(r'\([^)]*\)', ' ، ', text)

    # ۲. آکولاد → مکث متوسط
    text = _re.sub(r'\{[^}]*\}', ' . ', text)

    # ۳. خط تیره بلند → مکث متوسط
    text = _re.sub(r'[—–]+', ' . ', text)

    # ۴. سه‌نقطه و بیشتر
    text = _re.sub(r'\.{4,}', ' . . . ', text)
    text = _re.sub(r'\.{3}', ' . ', text)

    # ۵. لوله → مکث کوتاه
    text = _re.sub(r'\|+', ' ، ', text)

    # ۶. اسلش بین کلمات (نه در URL یا مسیر)
    text = _re.sub(
        r'(?<=[\u0600-\u06FF\w])\s*/\s*(?=[\u0600-\u06FF\w])',
        ' ، ', text
    )

    # ۷. پاک‌سازی فاصله‌ها و علائم تکراری
    text = _re.sub(r'\s+', ' ', text)
    text = _re.sub(r'\s+([،؛.!?])', r'\1', text)
    text = _re.sub(r'([،؛.!?])(?=[^\s،؛.!?])', r'\1 ', text)
    text = _re.sub(r'([،؛.!?])\s*[،؛.!?]+', r'\1', text)
    text = _re.sub(r'^\s*[،؛.!?]+\s*', '', text)
    text = _re.sub(r'\s*[،؛.!?]+\s*$', '', text)

    return text.strip()


# Wrap normalize_persian تا مکث‌ها بعد از نرمال‌سازی اعمال شوند
if callable(globals().get('normalize_persian')):
    _orig_normalize_persian = normalize_persian

    def normalize_persian(text: str) -> str:
        result = _orig_normalize_persian(text)
        return apply_pauses(result)
