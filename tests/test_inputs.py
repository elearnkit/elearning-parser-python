from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

from elearnkit_parser import ParseFailure, parse_bytes, parse_package, parse_path, parse_zip

FILES = {
    "imsmanifest.xml": """<manifest identifier="abc">
        <metadata><schemaversion>1.2</schemaversion><location>info/lom.xml</location></metadata>
        <organizations><organization identifier="org"><title>Jardín</title>
          <item identifier="sco" identifierref="r"/>
        </organization></organizations>
        <resources><resource identifier="r" scormtype="sco" href="go.html"/></resources>
        </manifest>""",
    "info/lom.xml": "<lom><general><description><string>🌱</string></description></general></lom>",
    "sendStatement.js": "",
}


def archive(entries):
    data = BytesIO()
    with ZipFile(data, "w", compression=ZIP_DEFLATED) as out:
        for key, value in entries.items():
            out.writestr(key, value)
    return data.getvalue()


class InputTest(TestCase):
    def test_stream_bytes_path_and_directory_agree(self):
        files = FILES | {"sendStatement.js": b"\xff", "movie.mp4": b"\xfe"}
        expected = parse_package(FILES)
        self.assertEqual(expected.description, "🌱")
        self.assertTrue(expected.xapi_enabled)
        content = archive(files)
        backing = BytesIO(content)
        self.assertEqual(parse_bytes(content), expected)
        self.assertEqual(parse_zip(backing), expected)
        self.assertFalse(backing.closed)
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for name, value in files.items():
                path = root / name
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(value.encode() if isinstance(value, str) else value)
            self.assertEqual(parse_path(root), expected)
            course = root / "course.zip"
            course.write_bytes(content)
            self.assertEqual(parse_path(str(course)), expected)
            self.assertEqual(parse_zip(course), expected)

    def test_invalid_zip_or_invalid_utf8(self):
        for content in (b"not a ZIP", archive({"cmi5.xml": b"\xff"})):
            self.assertEqual(parse_bytes(content), ParseFailure("PARSE"))
        self.assertEqual(parse_bytes(archive({"movie.mp4": b""})), ParseFailure("DETECTION"))

    def test_duplicate_manifest(self):
        data = BytesIO()
        with ZipFile(data, "w") as out:
            out.writestr("imsmanifest.xml", FILES["imsmanifest.xml"])
            with self.assertWarns(UserWarning):
                out.writestr("imsmanifest.xml", FILES["imsmanifest.xml"])
        self.assertEqual(parse_zip(data), ParseFailure("PARSE"))

    def test_metadata_limit_counts_across_files_only(self):
        size = sum(len(value.encode()) for value in FILES.values())
        data = archive(FILES | {"extra.bin": b"a" * (size + 10)})
        with patch("elearnkit_parser.inputs._MAX_BYTES", size):
            self.assertEqual(parse_bytes(data), parse_package(FILES))
        with patch("elearnkit_parser.inputs._MAX_BYTES", size - 1):
            self.assertEqual(parse_bytes(data), ParseFailure("PARSE"))

    def test_missing_path_is_a_filesystem_error(self):
        with TemporaryDirectory() as root:
            with self.assertRaises(FileNotFoundError):
                parse_path(Path(root, "missing.zip"))

    def test_directory_ignores_symlinks(self):
        with TemporaryDirectory() as root:
            path = Path(root)
            (path / "source.txt").write_text(FILES["imsmanifest.xml"], encoding="utf-8")
            (path / "imsmanifest.xml").symlink_to("source.txt")
            self.assertEqual(parse_path(path), ParseFailure("DETECTION"))

    def test_decoder_failures_are_package_errors(self):
        from lzma import LZMAError
        from zipfile import ZIP_BZIP2, ZIP_LZMA

        for kind, failure in ((ZIP_BZIP2, OSError("Invalid data stream")),
                              (ZIP_LZMA, LZMAError("Corrupt input data"))):
            data = BytesIO()
            with ZipFile(data, "w", compression=kind) as out:
                out.writestr("cmi5.xml", "<courseStructure/>")
            with patch("zipfile.ZipExtFile.read", side_effect=failure):
                self.assertEqual(parse_zip(data), ParseFailure("PARSE"))
            with patch("zipfile.ZipExtFile.read", side_effect=OSError(5, "I/O failure")):
                with self.assertRaises(OSError):
                    parse_zip(data)

    def test_directory_propagates_file_status_errors(self):
        with TemporaryDirectory() as root:
            Path(root, "cmi5.xml").touch()
            with patch.object(Path, "lstat", side_effect=PermissionError):
                with self.assertRaises(PermissionError):
                    parse_path(root)

    def test_unrelated_xml_encoding_does_not_block_metadata(self):
        self.assertEqual(parse_bytes(archive(FILES | {"unrelated.xml": b"\xff"})), parse_package(FILES))


class FullResponseTest(TestCase):
    def test_all_adapters_return_the_same_complete_record(self):
        import json
        from elearnkit_parser import parse_bytes_json, parse_package_json, parse_path_json, parse_zip_json

        raw = parse_package_json(FILES)
        result = json.loads(raw)
        self.assertTrue(result["valid"])
        self.assertTrue(result["metadata"]["xapiEnabled"])
        self.assertIn("🌱", raw)
        self.assertIn("lom", result["metadata"]["manifest"]["metadata"])
        self.assertEqual([], result["validation"]["allIssues"])
        wrapped = archive({"course/" + key: data for key, data in FILES.items()})
        self.assertEqual(raw, parse_bytes_json(wrapped))
        self.assertEqual(raw, parse_zip_json(BytesIO(archive(FILES))))
        with TemporaryDirectory() as path:
            for key, text in FILES.items():
                file = Path(path, key)
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(text, "utf-8")
            self.assertEqual(raw, parse_path_json(path))

    def test_organization_version_and_unreferenced_resource(self):
        import json
        from elearnkit_parser import parse_package_json

        xml = FILES["imsmanifest.xml"].replace("<schemaversion>1.2</schemaversion>", "").replace(
            "</organization>",
            "<metadata><schema>ADL SCORM</schema><schemaversion>1.2</schemaversion></metadata></organization>",
        ).replace("</resources>", '<resource identifier="asset" scormtype="asset"/></resources>')
        result = json.loads(parse_package_json({"imsmanifest.xml": xml}))
        self.assertTrue(result["valid"])
        validation = result["validation"]
        self.assertEqual(validation["warnings"], validation["allIssues"])
        self.assertEqual("ORPHANED_RESOURCE", validation["warnings"][0]["code"])
        self.assertEqual("resources/resource[@identifier='asset']", validation["warnings"][0]["location"])

    def test_failure_records(self):
        from elearnkit_parser import parse_bytes_json, parse_package_json

        self.assertEqual('{"error":"PARSE","validation":null}', parse_bytes_json(b"broken"))
        self.assertEqual('{"error":"DETECTION","validation":null}', parse_package_json({}))

    def test_serialization_preserves_decimal_scale_and_literal_escapes(self):
        from decimal import Decimal
        from elearnkit_parser._wire import encode

        self.assertEqual(
            '{"10":0.6000,"2":"\\u001A","text":"\\\\u001a🧭"}',
            encode({"2": "\x1a", "10": Decimal("0.6000"), "text": "\\u001a🧭"}),
        )
