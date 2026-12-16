import json
import unittest

from elearnkit_parser import parse_package, parse_package_json


def package(orgs, metadata=""):
    return {"imsmanifest.xml": f"""<Manifest identifier="m">
        <metadata><schemaversion>1.2</schemaversion>{metadata}</metadata>
        <Organizations default="main">{orgs}</Organizations>
        <resources><Resource identifier="r" href="r.html" scormtype="sco"/></resources>
        </Manifest>"""}


def org(tag, key, label):
    return (f'<{tag} identifier="{key}"><Title>{label}</Title>'
            f'<Item identifier="unit" identifierref="r"/></{tag}>')


class SpellingTests(unittest.TestCase):
    def test_last_organization_group(self):
        a = org("Organization", "other", "First")
        b = org("organization", "main", "Second")
        for body, title in [(a + b, "Second"), (b + a, "First"), (a, "First")]:
            with self.subTest(body=body):
                files = package(body)
                self.assertEqual(parse_package(files).title, title)
                data = json.loads(parse_package_json(files))["metadata"]["manifest"]
                items = data["organizations"]["organizationList"]
                self.assertEqual([item["title"] for item in items], [title])

    def test_significant_whitespace(self):
        files = package(org("organization", "a", "First") + org("organization", " main ", "Second"),
                        "<location> lom.xml </location>")
        files["lom.xml"] = "<lom><general><description><string>External</string></description></general></lom>"
        self.assertEqual(parse_package(files).title, "First")
        self.assertIsNone(parse_package(files).description)
        data = json.loads(parse_package_json(files))["metadata"]["manifest"]
        self.assertIsNone(data["metadata"]["lom"])

    def test_negative_duration(self):
        files = package(org("organization", "main", "Course"),
                        "<lom><technical><duration><duration>-1:00</duration></duration></technical></lom>")
        self.assertEqual(parse_package(files).error, "PARSE")
