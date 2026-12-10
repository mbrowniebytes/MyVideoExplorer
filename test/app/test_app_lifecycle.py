from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from MyVideoExplorer.app.app import App


def test_app_close_should_close_owned_resources_only_once():
    app = App.__new__(App)
    app._closed = False
    app.container = MagicMock()
    app.state_handler = MagicMock()

    app.close()
    app.close()

    app.container.close.assert_called_once_with()
    app.state_handler.close.assert_called_once_with()


def test_app_close_should_attempt_state_cleanup_when_container_close_fails():
    app = App.__new__(App)
    app._closed = False
    app.container = MagicMock()
    app.container.close.side_effect = RuntimeError("worker cleanup failed")
    app.state_handler = MagicMock()

    with pytest.raises(ExceptionGroup, match="Failed to close application resources"):
        app.close()

    app.state_handler.close.assert_called_once_with()
