from __future__ import annotations

import logging
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QLabel

from MyVideoExplorer.app_loading.app_loading import AppLoadingWidget
from MyVideoExplorer.lang.lang_loader import LangLoader
from MyVideoExplorer.utils.filesystem.file_util import FileUtil


@pytest.mark.parametrize("resource_state", ["missing", "unreadable", "invalid"])
def test_splash_optional_image_failure_should_keep_text_content(
    qtbot, tmp_path, monkeypatch, caplog, resource_state
):
    image_path = tmp_path / "app.png"
    if resource_state == "unreadable":
        image_path.mkdir()
    elif resource_state == "invalid":
        image_path.write_bytes(b"not an image")
    monkeypatch.setattr(
        FileUtil, "get_resource_path", staticmethod(lambda _path: str(image_path))
    )

    with caplog.at_level(logging.WARNING):
        widget = AppLoadingWidget()
    qtbot.addWidget(widget)

    labels = widget.findChildren(QLabel)
    assert labels[0].text() == "MyVideoExplorer"
    assert len(labels) == 2
    assert labels[1].text() in LangLoader.get_lang().loading_messages
    assert "optional splash image" in caplog.text


def test_splash_empty_loading_messages_should_use_fallback_text(
    qtbot, monkeypatch, caplog
):
    monkeypatch.setattr(
        FileUtil,
        "get_resource_path",
        staticmethod(
            lambda _path: str(Path(__file__).resolve().parents[2] / "asset/app.png")
        ),
    )
    monkeypatch.setattr(
        LangLoader,
        "get_lang",
        staticmethod(lambda _lang_code: SimpleNamespace(loading_messages=[])),
    )

    with caplog.at_level(logging.WARNING):
        widget = AppLoadingWidget()
    qtbot.addWidget(widget)

    labels = widget.findChildren(QLabel)
    assert len(labels) == 3
    assert labels[0].text() == "MyVideoExplorer"
    assert labels[1].pixmap() is not None
    assert not labels[1].pixmap().isNull()
    assert labels[-1].text() == "Loading..."
    assert "no loading messages" in caplog.text
