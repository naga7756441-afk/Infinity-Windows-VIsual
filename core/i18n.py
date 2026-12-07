"""Простой перевод интерфейса: T("русский", "english")."""
LANG = "ru"


def set_lang(lang):
    global LANG
    LANG = "en" if lang == "en" else "ru"


def T(ru, en):
    return en if LANG == "en" else ru
