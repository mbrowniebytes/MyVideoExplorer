from __future__ import annotations

from unittest.mock import patch

import pytest

from MyVideoExplorer.app import app_version


class TestAppVersion:
    """Verify that the version module reads and exposes the package version correctly."""

    def test_metadata_should_contain_version(self) -> None:
        metadata = app_version.get_app_metadata()
        assert "app_version" in metadata
        assert metadata["app_version"] == app_version.__version__
        # Editable install resolves a real version, not the fallback.
        assert app_version.__version__
        assert app_version.__version__ != "dev"

    def test_fallback_to_dev_when_package_not_found(self) -> None:
        # Simulate PackageNotFoundError to verify fallback behavior
        with patch(
            "MyVideoExplorer.app.app_version.version",
            side_effect=Exception("Package not found"),
        ):
            # Re-read the version to trigger the fallback
            fallback_version = app_version._read_version()
            assert fallback_version == "dev"

    @pytest.mark.parametrize(
        ("version_str", "expected"),
        [
            ("2026.11.16.008", "20261116-008"),  # CalVer with leading zeros
            ("2026.11.16.1", "20261116-001"),  # short build number is zero-padded
            ("dev", "dev"),  # development version passes through
            ("", ""),  # empty string passes through
            ("1.0.0", "1.0.0"),  # non-CalVer passes through
        ],
    )
    def test_format_version_for_display_should_convert_or_pass_through(
        self, version_str: str, expected: str
    ) -> None:
        assert app_version.format_version_for_display(version_str) == expected
