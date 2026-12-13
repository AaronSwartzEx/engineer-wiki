from __future__ import annotations

import hashlib
import unittest
from pathlib import Path
from urllib.parse import quote


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
RAW_ROOT = REPOSITORY_ROOT / "tests" / "fixtures" / "engineering-wiki-sample" / "raw"
EXPECTED_FILE_HASHES = {
    "docs/startup-design.docx": "c4435a85346871a7540f4bac85d4f69c3c5be01fb9a49010e48154603f044565",
    "src/startup.cpp": "e5bfe1e963bc37cf7a0fc46118d3291085be1410a66156aada54b5a24acece6c",
}
EXPECTED_REVISION = "sha256:2ce88416cee42c393abe8d8c913361e56e3cdeb2ed8e02eb83830018922b9a0d"


def _raw_files() -> list[Path]:
    files = []
    for path in RAW_ROOT.rglob("*"):
        if path.is_symlink():
            raise AssertionError(f"Fixture Raw Source must not contain symlinks: {path}")
        if path.is_file():
            files.append(path)
    return files


def _filesystem_revision_v1(files: list[Path]) -> str:
    records: list[tuple[bytes, bytes]] = []
    for path in files:
        relative_path = path.relative_to(RAW_ROOT).as_posix()
        encoded_path = quote(relative_path, safe="/-._~", encoding="utf-8")
        file_digest = hashlib.sha256(path.read_bytes()).hexdigest()
        record = f"{encoded_path}\t{file_digest}\n".encode("utf-8")
        records.append((encoded_path.encode("utf-8"), record))

    records.sort(key=lambda item: item[0])
    inventory = b"".join(record for _, record in records)
    return f"sha256:{hashlib.sha256(inventory).hexdigest()}"


class FixtureRevisionTests(unittest.TestCase):
    def test_raw_file_set_is_fixed(self) -> None:
        actual = {path.relative_to(RAW_ROOT).as_posix() for path in _raw_files()}
        self.assertEqual(actual, set(EXPECTED_FILE_HASHES))

    def test_raw_file_sha256_matches_manifest(self) -> None:
        actual = {
            path.relative_to(RAW_ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in _raw_files()
        }
        self.assertEqual(actual, EXPECTED_FILE_HASHES)

    def test_cpp_fixture_is_checked_out_with_lf(self) -> None:
        source = (RAW_ROOT / "src" / "startup.cpp").read_bytes()
        self.assertTrue(source.endswith(b"\n"), "startup.cpp must end with LF")
        self.assertNotIn(b"\r", source, "startup.cpp must not contain CR / CRLF line endings")

    def test_filesystem_revision_v1_matches_expected(self) -> None:
        self.assertEqual(_filesystem_revision_v1(_raw_files()), EXPECTED_REVISION)


if __name__ == "__main__":
    unittest.main()