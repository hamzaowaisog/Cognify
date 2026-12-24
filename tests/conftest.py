import os, sys, tempfile

import pytest

# Keep Cognify's caches (graph, PR text, the bypass word list, eval suites) out of the real home folder.
_HOME = tempfile.mkdtemp(prefix="cognify-test-home-")
os.environ["HOME"] = _HOME
os.environ["COGNIFY_CACHE"] = os.path.join(_HOME, ".cache", "cognify")
os.environ.pop("COGNIFY_PRS", None)
os.environ.pop("COGNIFY_MEMORY", None)
os.environ.pop("COGNIFY_TOML", None)
os.environ.pop("XDG_CONFIG_HOME", None)  # the cache signing key goes under the test home too

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO = os.path.join(HERE, "demo")
sys.path.insert(0, DEMO)


@pytest.fixture(scope="session")
def demo_repo(tmp_path_factory):
    import make_repo
    return make_repo.make(str(tmp_path_factory.mktemp("shelfwise") / "shelfwise"))
