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

    def test_aicc_root_parameters_and_scores_follow_the_java_model(self):
        import json
        from elearnkit_parser import parse_package_json

        files = {
            "map.crs": "[Course]\nCourse_ID=map\nCourse_Title=Map",
            "map.cst": "block,member\nROOT,TWO\nROOT,ONE",
            "map.des": "system_id,title\nONE,North\nTWO,East",
            "map.au": "system_id,file_name,web_launch,mastery_score,max_score\n"
                      "ONE,a.html,a=1,1,1e-309\nTWO,b.html#section,b=2,0.5%,100",
        }
        manifest = json.loads(parse_package_json(files))["metadata"]["manifest"]
        self.assertEqual("b.html#section?b=2", manifest["launchUrl"])
        self.assertEqual([1, 0.5], [u["masteryScoreNormalized"] for u in manifest["assignableUnits"]])

    def test_java_cmi5_lists_direct_units_first_and_groups_repeated_local_names(self):
        import json
        from elearnkit_parser import parse_package_json

        source = """<courseStructure xmlns="https://w3id.org/xapi/profiles/cmi5/v1/CourseStructure.xsd">
          <course id="course"><title><langstring>Course</langstring></title></course>
          <block id="block"><au id="nested"><url>nested.html</url></au></block>
          <au id="direct"><url>direct.html</url><contextTemplate>
            <a:mode xmlns:a="urn:first">one</a:mode><b:mode xmlns:b="urn:second">two</b:mode>
          </contextTemplate></au>
        </courseStructure>"""
        metadata = json.loads(parse_package_json({"cmi5.xml": source}))["metadata"]
        self.assertEqual(["direct", "nested"], metadata["assignableUnitIds"])
        self.assertEqual(["one", "two"], metadata["assignableUnitContextTemplates"]["direct"]["mode"])

    def test_java_validation_uses_literal_legacy_references_and_skips_item_duplicates(self):
        import json
        from elearnkit_parser import parse_package_json

        xml = FILES["imsmanifest.xml"].replace("info/lom.xml", "./other/../info/lom.xml").replace(
            "</organization>", '<item identifier="sco" identifierref=" r "/></organization>'
        )
        result = json.loads(parse_package_json({**FILES, "imsmanifest.xml": xml}))
        self.assertIsNone(result["metadata"]["manifest"]["metadata"]["lom"])
        self.assertEqual(["SCORM12_MISSING_RESOURCE_REF"],
                         [i["code"] for i in result["validation"]["errors"]])

    def test_last_threshold_supplies_both_summary_and_full_completion_values(self):
        import json
        from elearnkit_parser import parse_package_json

        xml = FILES["imsmanifest.xml"].replace("1.2</schemaversion>", "2004 4th Edition</schemaversion>")
        xml = xml.replace('identifierref="r"/>', 'identifierref="r">'
                          '<completionThreshold progressWeight="0.2" minProgressMeasure="0.1"/>'
                          '<completionThreshold progressWeight="0.7" minProgressMeasure="0.9"/>'
                          '</item>')
        files = {"imsmanifest.xml": xml}
        summary = parse_package(files).to_dict()["details"]["completionThresholds"]
        metadata = json.loads(parse_package_json(files))["metadata"]
        self.assertEqual(0.7, summary["sco"]["progressWeight"])
        self.assertEqual(0.9, summary["sco"]["minProgressMeasure"])
        self.assertEqual(summary, metadata["completionThresholds"])

    def test_unclosed_cdata_cannot_be_repaired(self):
        from elearnkit_parser import parse_package_json

        files = {**FILES, "info/lom.xml": "<lom>one & two" + "<![CDATA[" * 10000}
        self.assertEqual('{"error":"PARSE","validation":null}', parse_package_json(files))

    def test_deep_prerequisite_tree_serializes_without_recursive_calls(self):
        from elearnkit_parser import parse_package_json

        files = {
            "course.crs": "[Course]\nCourse_ID=map\nCourse_Title=Map",
            "course.cst": "block,member,prerequisites\nROOT,A,\nROOT,B," + "!" * 10000 + "A",
            "course.des": "system_id,title\nA,North\nB,East",
            "course.au": "system_id,file_name\nA,a.html\nB,b.html",
        }
        record = parse_package_json(files)
        self.assertIn('"ast":{"children":[{"children":[', record)
        self.assertTrue(record.endswith('"warnings":[]}}'))

    def test_lom_repair_respects_comments_and_processing_instructions(self):
        import json
        from elearnkit_parser import parse_package_json

        lom = ("<lom><!-- <![CDATA[ --><?legacy <![CDATA[ ?><general><description>"
               "<string>A & B <![CDATA[<!-- & <?]]></string></description></general></lom>")
        files = {**FILES, "info/lom.xml": lom}
        metadata = json.loads(parse_package_json(files))["metadata"]["manifest"]["metadata"]
        strings = metadata["lom"]["general"]["description"]["langStrings"]
        self.assertEqual("A & B <!-- & <?", strings[0]["value"])


class ProviderTest(TestCase):
    def test_custom_provider(self):
        from elearnkit_parser import file_exists_batch, full_path, parse_access, parse_access_json, parse_package_json

        class Provider:
            root = "bucket/course"

            def list_files(self, directory):
                return [*FILES, "extra.xml"]

            def file_exists(self, name):
                return name in FILES

            def open(self, name):
                streams[name] = BytesIO(FILES[name].encode())
                return streams[name]

        provider = Provider()
        streams = {}
        self.assertEqual(full_path(provider, "a"), "bucket/course/a")
        self.assertEqual(full_path(provider, "/a"), "a")
        self.assertEqual(file_exists_batch(provider, ["info/lom.xml", "missing"]),
                         {"info/lom.xml": True, "missing": False})
        self.assertEqual(parse_access_json(provider), parse_package_json(FILES))
        self.assertEqual(set(streams), {"imsmanifest.xml", "info/lom.xml"})
        self.assertTrue(all(stream.closed for stream in streams.values()))
        with patch("elearnkit_parser.inputs._MAX_BYTES", 1):
            self.assertEqual(parse_access(provider), ParseFailure("PARSE"))
        self.assertTrue(streams["imsmanifest.xml"].closed)

    def test_independent_operations(self):
        import json
        from elearnkit_parser import (
            ParserOptions, detect_module_type, parse_only_json, parse_package_json,
            validate_package_json,
        )

        self.assertEqual(detect_module_type({"cmi5.xml": "<broken", "tincan.xml": ""}), "CMI5")
        self.assertEqual(detect_module_type({"a.au": "", "a.crs": ""}), "AICC")
        self.assertIsNone(detect_module_type({}))
        full = json.loads(parse_package_json(FILES))
        with patch("elearnkit_parser._full.scorm_issues", side_effect=AssertionError):
            self.assertEqual(json.loads(parse_only_json(FILES)), full["metadata"])
        self.assertEqual(json.loads(validate_package_json(FILES)), full["validation"])
        size = len(FILES["imsmanifest.xml"].encode())
        self.assertEqual(parse_package(FILES, options=ParserOptions(size)), parse_package(FILES))
        self.assertEqual(parse_package(FILES, options=ParserOptions(size - 1)), ParseFailure("PARSE"))
        with self.assertRaises(ValueError):
            ParserOptions(-1)

    def test_registry(self):
        from elearnkit_parser import DetectionError, ParserOptions, ParserRegistry

        class Access:
            root = "store"

            def file_exists(self, path):
                return path == "custom"

            def list_files(self, directory):
                return ["cmi5.xml", "tincan.xml"]

            def open(self, name):
                raise AssertionError("unnecessary open")

        a = Access()
        r = ParserRegistry()
        self.assertEqual([p.priority for p in r.plugins], [100, 90, 80, 40])
        first = r.register_detector("first", 101, lambda a: "CUSTOM" if a.file_exists("custom") else None)
        second = r.register_detector("second", 101, lambda _: "OTHER")
        skip = r.register_detector("skip", 102, lambda _: None)
        self.assertEqual(r.detect(a), "CUSTOM")
        with self.assertRaises(DetectionError):
            r.parse_json(a)
        r.register_parser("CUSTOM", lambda *_: "old")
        r.register_parser("CUSTOM", lambda a, opt: f'["{a.root}",{opt.max_manifest_size}]')
        self.assertEqual(r.parse_json(a, ParserOptions(42)), '["store",42]')
        self.assertTrue(r.unregister_parser("CUSTOM"))
        self.assertFalse(r.unregister_parser("CUSTOM"))
        self.assertTrue(r.unregister_detector(first))
        self.assertFalse(r.unregister_detector(first))
        self.assertEqual(r.detect(a), "OTHER")
        r.unregister_detector(second)
        r.unregister_detector(skip)
        r.unregister_parser("CMI5")
        with self.assertRaises(DetectionError):
            r.parse_json(a)
        r.unregister_detector(r.plugins[1])
        self.assertEqual(r.detect(a), "XAPI")
        self.assertEqual(ParserRegistry().detect(a), "CMI5")
        for p in r.plugins:
            r.unregister_detector(p)
        with self.assertRaises(DetectionError):
            r.detect(a)
        r.register_detector("broken", 200, lambda a: a.open("anything"))
        with self.assertRaisesRegex(AssertionError, "unnecessary open"):
            r.detect(a)

    def test_bounded_cache(self):
        from elearnkit_parser import CachedFileAccess

        class Access:
            root = "store"
            calls = 0

            def file_exists(self, path):
                return False

            def list_files(self, directory):
                return ["file"]

            def open(self, name):
                self.calls += 1
                if self.calls == 1:
                    raise OSError("read failed")
                return BytesIO(b"abc")

        access = Access()
        cache = CachedFileAccess(access, 2, 3)
        with self.assertRaises(OSError):
            cache.open("file")
        with cache.open("file") as stream:
            self.assertEqual(stream.read(1), b"a")
        for _ in range(2):
            with cache.open("file") as stream:
                self.assertEqual(stream.read(), b"abc")
        self.assertEqual(access.calls, 3)
        self.assertFalse(cache.file_exists("missing"))
        self.assertFalse(cache.file_exists("missing"))
        self.assertEqual(cache.statistics["hits"], 2)
        cache.list_files("")
        self.assertEqual(cache.statistics["bytes"], 0)
        small = CachedFileAccess(access, 2, 2)
        with small.open("file") as stream:
            self.assertEqual(stream.read(), b"abc")
        self.assertEqual(small.statistics["entries"], 0)
        with cache.open("file") as pending:
            cache.clear_caches()
            pending.read()
        self.assertEqual(cache.statistics["entries"], 0)

    def test_registry_names_and_invalid_utf8(self):
        import json
        from elearnkit_parser import DetectionError, ParserRegistry, detect_module_type

        class Provider:
            root = ""

            def list_files(self, directory):
                return list(self.entries)

            def open(self, path):
                return BytesIO(self.entries[path])

        registry = ParserRegistry()
        provider = Provider()
        provider.entries = {"imsmanifest.xml": b"\xff"}
        with self.assertRaises(DetectionError):
            registry.detect(provider)
        self.assertEqual(json.loads(registry.parse_json(provider)), {"error": "PARSE", "validation": None})
        provider.entries = {"extras/course.au": b"", "extras/course.crs": b"", "tincan.xml": b""}
        self.assertEqual(registry.detect(provider), "XAPI")
        self.assertEqual(detect_module_type(dict.fromkeys(provider.entries, "")), "XAPI")
        self.assertEqual(detect_module_type(FILES | {"IMSMANIFEST.XML": "<broken"}), "SCORM_12")
        for name in ("IMSManifest.xml", "CMI5.XML", "TinCan.xml"):
            self.assertIsNone(detect_module_type({name: FILES["imsmanifest.xml"]}))

    def test_cache_readinto_validates_byte_view_before_reading(self):
        from array import array
        from elearnkit_parser import CachedFileAccess

        class Provider:
            def open(self, path):
                return BytesIO(b"abcdefgh")

        with CachedFileAccess(Provider()).open("x") as reader:
            with self.assertRaises(TypeError):
                reader.readinto(b"readonly")
            with self.assertRaises(TypeError):
                reader.readinto(memoryview(bytearray(4))[::2])
            target = array("I", [0])
            self.assertEqual(reader.readinto(target), target.itemsize)
            self.assertEqual(target.tobytes(), b"abcdefgh"[:target.itemsize])
