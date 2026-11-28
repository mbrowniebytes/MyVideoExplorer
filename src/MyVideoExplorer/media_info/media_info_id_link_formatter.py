from __future__ import annotations

import re
from html import escape
from typing import Any


class MediaInfoIdLinkFormatter:
    """Formats known media IDs as small HTML links for label widgets."""

    KNOWN_EXTERNAL_ID_TYPES_WITHOUT_LABEL = {"imdbid", "tmdbid"}
    IMDB_ID_PATTERN = re.compile(r"tt[0-9]+", re.ASCII)
    TMDB_ID_PATTERN = re.compile(r"[0-9]+", re.ASCII)

    def build_id_html_values(self, media_id_items: list[dict[str, Any]]) -> list[str]:
        formatted_id_html_values: list[str] = []

        for media_id_item in media_id_items:
            media_id_type = str(media_id_item.get("type") or "")
            media_id_value = str(media_id_item.get("id") or "")

            if media_id_type == "imdbid" and self.IMDB_ID_PATTERN.fullmatch(
                media_id_value
            ):
                formatted_id_html_values.append(
                    f'<a href="https://www.imdb.com/title/{media_id_value}/">IMDb</a> '
                )
            elif media_id_type == "tmdbid" and self.TMDB_ID_PATTERN.fullmatch(
                media_id_value
            ):
                formatted_id_html_values.append(
                    f'<a href="https://www.themoviedb.org/movie/{media_id_value}/">TMDB</a> '
                )
            else:
                formatted_id_html_values.append(f"<i>{escape(media_id_type)}</i> ")

        return formatted_id_html_values

    def build_id_detail_html_values(
        self, media_id_items: list[dict[str, Any]]
    ) -> list[str]:
        formatted_id_html_values: list[str] = []

        for media_id_item in media_id_items:
            media_id_type = str(media_id_item.get("type") or "")
            media_id_value = str(media_id_item.get("id") or "")
            display_value = escape(f"{media_id_type}: {media_id_value}")

            if media_id_type == "imdbid" and self.IMDB_ID_PATTERN.fullmatch(
                media_id_value
            ):
                formatted_id_html_values.append(
                    f'<a href="https://www.imdb.com/title/{media_id_value}/">'
                    f"{display_value}</a>"
                )
            elif media_id_type == "tmdbid" and self.TMDB_ID_PATTERN.fullmatch(
                media_id_value
            ):
                formatted_id_html_values.append(
                    f'<a href="https://www.themoviedb.org/movie/{media_id_value}/">'
                    f"{display_value}</a>"
                )
            else:
                formatted_id_html_values.append(f"<i>{display_value}</i>")

        return formatted_id_html_values

    def should_hide_id_label(self, media_id_type: str) -> bool:
        return (
            isinstance(media_id_type, str)
            and media_id_type in self.KNOWN_EXTERNAL_ID_TYPES_WITHOUT_LABEL
        )
