from __future__ import annotations

from PySide6.QtGui import QTextDocument

from MyVideoExplorer.media_info.media_info_id_link_formatter import (
    MediaInfoIdLinkFormatter,
)


def test_build_id_html_values_with_supported_ids_should_use_fixed_provider_hosts():
    formatter = MediaInfoIdLinkFormatter()

    assert formatter.build_id_html_values(
        [
            {"type": "imdbid", "id": "tt1234567"},
            {"type": "tmdbid", "id": "123"},
        ]
    ) == [
        '<a href="https://www.imdb.com/title/tt1234567/">IMDb</a> ',
        '<a href="https://www.themoviedb.org/movie/123/">TMDB</a> ',
    ]


def test_build_id_html_values_with_untrusted_metadata_should_escape_or_reject_links():
    formatter = MediaInfoIdLinkFormatter()

    formatted_values = formatter.build_id_html_values(
        [
            {"type": 'imdbid"><img src=x>', "id": "tt123"},
            {"type": "imdbid", "id": 'tt123"><img src="https://evil.test"'},
            {"type": "tmdbid", "id": "12/../?redirect=https://evil.test"},
            {"type": "tmdbid", "id": ""},
            {"type": "custom&<type>", "id": "<script>alert(1)</script>"},
        ]
    )

    assert formatted_values == [
        "<i>imdbid&quot;&gt;&lt;img src=x&gt;</i> ",
        "<i>imdbid</i> ",
        "<i>tmdbid</i> ",
        "<i>tmdbid</i> ",
        "<i>custom&amp;&lt;type&gt;</i> ",
    ]
    assert all(
        "<img" not in value and "<script" not in value for value in formatted_values
    )
    assert formatter.should_hide_id_label("imdbid")
    assert formatter.should_hide_id_label("tmdbid")
    assert not formatter.should_hide_id_label('imdbid" onmouseover="alert(1)')


def test_formatted_values_with_rich_text_should_preserve_safe_links_and_literal_text():
    formatter = MediaInfoIdLinkFormatter()
    valid_link, unsafe_type = formatter.build_id_html_values(
        [
            {"type": "imdbid", "id": "tt1234567"},
            {"type": 'imdbid"><img src=x>', "id": "tt123"},
        ]
    )
    document = QTextDocument()

    document.setHtml(valid_link)
    link_cursor = document.find("IMDb")
    assert document.toPlainText().strip() == "IMDb"
    assert link_cursor.charFormat().anchorHref() == (
        "https://www.imdb.com/title/tt1234567/"
    )

    document.setHtml(unsafe_type)
    untrusted_cursor = document.find("imdbid")
    assert 'imdbid"><img src=x>' in document.toPlainText()
    assert untrusted_cursor.charFormat().anchorHref() == ""
