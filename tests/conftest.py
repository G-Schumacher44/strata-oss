import pytest


@pytest.fixture(autouse=True)
def _isolate_validation_log(tmp_path_factory, monkeypatch):
    """`strata validate` logs under ~/.strata/logs; never let tests touch the real home."""
    monkeypatch.setenv(
        "CONDUCTOR_VALIDATION_LOG", str(tmp_path_factory.mktemp("vlog") / "validation.log")
    )


_SUBMODULES = ("tests/lookml/gcs_analytics", "tests/lookml/thelook")


def pytest_sessionstart(session):
    """Many tests read the LookML fixture submodules. Without them they fail with unrelated
    errors (a KeyError on a missing PDT, for one), so stop once, up front, with the fix."""
    root = session.config.rootpath
    empty = [p for p in _SUBMODULES if not any((root / p).rglob("*.lkml"))]
    if empty:
        raise pytest.UsageError(
            f"fixture submodule(s) not checked out: {', '.join(empty)}. "
            "Run: git submodule update --init --recursive"
        )
