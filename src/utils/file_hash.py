import hashlib
from os import PathLike

def file_sha256(path: str | PathLike[str]) -> str:
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()
