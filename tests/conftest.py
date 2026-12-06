from pathlib import Path

import pytest

from reklamacije.infrastructure.paths import ENV_OVERRIDE, AppPaths


@pytest.fixture
def data_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "MJ" / "DnevnikReklamacija"
    monkeypatch.setenv(ENV_OVERRIDE, str(root))
    return root


@pytest.fixture
def app_paths(data_root: Path) -> AppPaths:
    from reklamacije.infrastructure.paths import ensure_layout

    return ensure_layout(AppPaths(data_root))
