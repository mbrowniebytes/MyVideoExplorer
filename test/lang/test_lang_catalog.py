from __future__ import annotations

import pytest

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.lang.lang_loader import LangLoader


def test_get_lang_with_default_code_should_return_english_catalog():
    assert isinstance(LangLoader.get_lang(), LangEn)
    assert isinstance(LangLoader.get_lang("en"), LangEn)


def test_get_lang_with_unsupported_code_should_raise_error():
    with pytest.raises(NotImplementedError, match="Language 'fr' is not supported"):
        LangLoader.get_lang("fr")


def test_english_catalog_should_preserve_feature_group_attribute_contract():
    lang = LangLoader.get_lang()

    assert isinstance(lang, LangEn)
    assert "configured media roots" in lang.ui.folder_list.root_controls_refresh_failed
    assert "ASCII" in lang.ui.tag_cloud.invalid_tag_name_error


def test_catalog_with_required_progress_stages_should_include_nonempty_messages():
    lang = LangLoader.get_lang()
    required_progress_stages = {
        "scanning_media_subfolders",
        "saving_media_data",
        "cleaning_old_media_records",
        "preparing_media_rows",
        "writing_media_rows",
        "saving_media_rows",
        "saved_media_rows",
        "saving_stats",
        "saved_stats",
        "done",
    }

    assert required_progress_stages <= lang.scan_progress.keys()
    assert all(lang.scan_progress[key].strip() for key in required_progress_stages)
    assert lang.loading_messages
    assert all(message.strip() for message in lang.loading_messages)


def test_catalog_templates_with_values_should_format_expected_arguments():
    lang = LangLoader.get_lang()

    assert lang.ui.file_list.title_with_count.format(count=3) == "Folder Contents: (3)"
    assert (
        lang.ui.file_list.tooltip_item.format(
            name="clip.mp4", type="video", path="media/clip.mp4"
        )
        == "Name: clip.mp4\nType: video\nPath: media/clip.mp4"
    )
    assert lang.ui.folder_filter.remove_tag_tooltip.format(tag="Sci-Fi") == (
        "Remove tag 'Sci-Fi'"
    )
    assert lang.ui.image_list.play_with.format(label="VLC") == "Play with VLC"
    assert lang.ui.compare.page.format(current=2, total=5) == "Page 2 / 5"
