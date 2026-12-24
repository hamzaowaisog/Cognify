"""Saved graphs are pickles, so a cache file is loaded only with a valid signature from the user's own key."""
import os, pickle

from cognify import cc
from cognify.files import sign, unsign


class Boom:
    def __reduce__(self):
        return (os.system, ("touch boom-was-run",))


def test_sign_round_trip_and_tamper():
    blob = sign(b"graph bytes")
    assert unsign(blob) == b"graph bytes"
    assert unsign(blob[:-1] + b"X") is None
    assert unsign(b"graph bytes") is None


def test_unsigned_pickle_in_cache_is_rebuilt_not_loaded(demo_repo, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    g, sha, built = cc.load_graph(demo_repo)
    path = cc.graph_path(demo_repo, sha)
    with open(path, "wb") as f:  # a planted, unsigned pickle that would run a command when loaded
        f.write(pickle.dumps(Boom()))
    g2, _, built2 = cc.load_graph(demo_repo)
    assert built2 and not (tmp_path / "boom-was-run").exists()
    with open(path, "rb") as f:
        assert unsign(f.read()) is not None  # rebuilt and signed again
    _, _, built3 = cc.load_graph(demo_repo)
    assert not built3
