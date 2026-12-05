from __future__ import annotations

from MyVideoExplorer.lang.lang_en import LangEn


class LangLoader:
    """Provide the currently supported English string catalog.

    The application is intentionally English-only until another locale is
    implemented and propagated through startup, workers, and UI components.
    """

    @staticmethod
    def get_lang(lang_code: str = "en") -> LangEn:
        """Return the English catalog or reject an unsupported language code."""
        if lang_code != "en":
            raise NotImplementedError(f"Language '{lang_code}' is not supported")
        return LangEn()
