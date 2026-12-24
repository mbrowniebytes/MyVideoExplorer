from __future__ import annotations

from MyVideoExplorer.lang.lang_en import LangEn

MEDIA_INFO_SECTION_COMMON = "section_common"
MEDIA_INFO_SECTION_PLOT = "section_plot"
MEDIA_INFO_SECTION_IDS = "section_ids"
MEDIA_INFO_SECTION_VIDEOS = "section_videos"
MEDIA_INFO_SECTION_AUDIOS = "section_audios"
MEDIA_INFO_SECTION_SUBTITLES = "section_subtitles"
MEDIA_INFO_SECTION_ACTORS = "section_actors"

MEDIA_INFO_VIEW_MODE_DEFAULT = "media_info"
MEDIA_INFO_VIEW_MODE_IMAGE_LIST = "image_list"

MEDIA_INFO_CORE_SECTION_IDS = [
    MEDIA_INFO_SECTION_COMMON,
    MEDIA_INFO_SECTION_PLOT,
    MEDIA_INFO_SECTION_IDS,
]

MEDIA_INFO_MEDIA_SECTION_IDS = [
    MEDIA_INFO_SECTION_VIDEOS,
    MEDIA_INFO_SECTION_AUDIOS,
    MEDIA_INFO_SECTION_SUBTITLES,
]

MEDIA_INFO_SECTIONS_HIDDEN_IN_IMAGE_LIST = [
    MEDIA_INFO_SECTION_VIDEOS,
    MEDIA_INFO_SECTION_AUDIOS,
    MEDIA_INFO_SECTION_SUBTITLES,
]


def get_media_info_toolbar_section_definitions(
    view_mode: str, lang: LangEn
) -> list[tuple[str, str]]:
    section_ids = list(MEDIA_INFO_CORE_SECTION_IDS)

    if view_mode != MEDIA_INFO_VIEW_MODE_IMAGE_LIST:
        section_ids.extend(MEDIA_INFO_MEDIA_SECTION_IDS)

    section_ids.append(MEDIA_INFO_SECTION_ACTORS)
    media_info_strings = lang.ui.media_info
    labels_by_section_id = {
        MEDIA_INFO_SECTION_COMMON: media_info_strings.section_common,
        MEDIA_INFO_SECTION_PLOT: media_info_strings.section_plot,
        MEDIA_INFO_SECTION_IDS: media_info_strings.section_ids,
        MEDIA_INFO_SECTION_VIDEOS: media_info_strings.section_videos,
        MEDIA_INFO_SECTION_AUDIOS: media_info_strings.section_audios,
        MEDIA_INFO_SECTION_SUBTITLES: media_info_strings.section_subtitles,
        MEDIA_INFO_SECTION_ACTORS: media_info_strings.section_actors,
    }
    return [
        (section_id, labels_by_section_id[section_id])
        for section_id in section_ids
    ]
