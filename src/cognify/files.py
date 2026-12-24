"""Small file helpers: owner-only folders, atomic writes, and checks before loading a cached file."""
import hashlib, hmac, os, stat, tempfile


def private_dir(path):
    """Create `path` (and parents) readable by the owner only, and tighten it if it already exists."""
    os.makedirs(path, mode=0o700, exist_ok=True)
    try:
        if os.name == "posix" and stat.S_IMODE(os.stat(path).st_mode) & 0o077:
            os.chmod(path, 0o700)
    except OSError:
        pass
    return path


def atomic_write(path, data):
    """Write bytes or text to a unique temporary file in the same folder, then move it into place, so readers never
    see a half-written file and two writers never share a temporary file."""
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".tmp-", suffix=os.path.basename(path))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data.encode("utf-8") if isinstance(data, str) else data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def safe_to_load(path):
    """Only load a cached file this user owns and nobody else can write to (it is a pickle, which runs code)."""
    if os.name != "posix":
        return True
    try:
        st = os.stat(path)
    except OSError:
        return False
    return st.st_uid == os.getuid() and not (st.st_mode & 0o022)


# ---------------------------------------------------------------- signed cache files
# Saved graphs are pickles, and loading a pickle runs code. Besides the owner check above, every saved graph carries
# an HMAC made with a key that only you can read, kept outside the cache folder (so a cache folder shared through
# COGNIFY_CACHE can't hold a forged graph). A file without a valid signature is rebuilt, never loaded.
_MAGIC = b"COGNIFY-SIGNED-1\n"


def _key_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "cognify", "cache.key")


def _key():
    path = _key_path()
    try:
        if safe_to_load(path) and not (os.name == "posix" and os.stat(path).st_mode & 0o044):
            with open(path, "rb") as f:
                k = f.read()
            if len(k) >= 32:
                return k
    except OSError:
        pass
    private_dir(os.path.dirname(path))
    k = os.urandom(32)
    fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(k)
    os.replace(path + ".tmp", path)  # a new key: graphs signed with the old one are rebuilt
    return k


def sign(data):
    """The bytes to save: a header, the HMAC-SHA256 of `data` and `data`."""
    return _MAGIC + hmac.new(_key(), data, hashlib.sha256).digest() + data


def unsign(blob):
    """`data` from bytes made by sign(), or None when the signature is missing or wrong."""
    if not blob.startswith(_MAGIC):
        return None
    mac, data = blob[len(_MAGIC):len(_MAGIC) + 32], blob[len(_MAGIC) + 32:]
    return data if hmac.compare_digest(mac, hmac.new(_key(), data, hashlib.sha256).digest()) else None
