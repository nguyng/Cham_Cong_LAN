import hashlib


def inspect_file_payload(filename: object, payload: bytes) -> dict:
    if isinstance(filename, str):
        filename = filename.strip()
    if (
        not isinstance(filename, str)
        or not filename
        or len(filename) > 255
        or filename in {".", ".."}
        or "/" in filename
        or "\\" in filename
        or any(ord(character) < 32 for character in filename)
    ):
        raise ValueError("Tên tệp không hợp lệ")
    return {
        "filename": filename,
        "size_bytes": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
    }
