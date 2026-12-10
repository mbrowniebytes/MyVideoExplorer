from __future__ import annotations

from PySide6.QtCore import Qt

from MyVideoExplorer.widgets.labels.label_value_widget import LabelValueWidget


def test_label_value_widget_should_render_metadata_markup_as_plain_text(qtbot):
    value = "<b>literal</b> & <script>text</script>"
    widget = LabelValueWidget("Title", value)
    qtbot.addWidget(widget)

    assert widget.label_value.textFormat() == Qt.TextFormat.PlainText
    assert widget.label_value.text() == value


def test_label_value_widget_should_opt_into_rich_text_for_explicit_links(qtbot):
    link = '<a href="https://example.test/id">identifier</a>'
    widget = LabelValueWidget("IDs", link, is_link=True)
    qtbot.addWidget(widget)

    assert widget.label_value.textFormat() == Qt.TextFormat.RichText
    assert widget.label_value.openExternalLinks()
    assert widget.label_value.text() == link
