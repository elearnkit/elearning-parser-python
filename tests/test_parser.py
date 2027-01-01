import json
import unittest

from elearnkit_parser import (
    AiccDetails, AiccPrerequisite, Cmi5Details, CompletionThreshold, Diagnostic,
    ModuleMetadata, ParseFailure, Scorm12Details, Scorm2004Details, TinCanDetails,
    parse_package, parse_package_json,
)


def manifest(items, resources, version="1.2", metadata=""):
    return f"""<manifest identifier="lesson" xmlns:adl="urn:adl">
        <metadata><schemaversion>{version}</schemaversion>{metadata}</metadata>
        <organizations default="main"><organization identifier="main">
        <title>Geography</title>{items}
        </organization></organizations><resources>{resources}</resources></manifest>"""


ITEM = '<item identifier="item_1" identifierref="map"/>'
RESOURCE = '<resource identifier="map" adl:scormtype="sco" href="map.html"/>'
AICC = {
    "city.CRS": "[Course]\nCourse_ID=atlas\nCourse_Title=Atlas",
    "city.au": "system_id,file_name\nA,a.html\nB,b.html\nC,c.html",
    "city.des": 'system_id,description\nB,"Choose a city, then ""Start"""\nA,Explore',
    "city.cst": 'block,member,prerequisites\nbranch,A,\nrOoT,B,"!A | *C & A"',
}


class PackageTest(unittest.TestCase):
    def test_older_rollup_rules_preserve_percent_scale(self):
        item = ITEM.replace(
            "/>",
            '><sequencing><rollupRules><rollupRule minimumPercent="-0.000"/>'
            '</rollupRules></sequencing></item>',
        )
        for edition in ("2nd", "3rd"):
            with self.subTest(edition=edition):
                xml = manifest(item, RESOURCE, f"2004 {edition} Edition")
                full = json.loads(parse_package_json({"imsmanifest.xml": xml}))
                org = full["metadata"]["manifest"]["organizations"]["organizationList"][0]
                rules = org["items"][0]["sequencing"]["rollupRules"]["rollupRuleList"]
                self.assertEqual("0.000", rules[0]["minimumPercent"])
                self.assertNotIn("authoredMinimumPercent", rules[0])

    def test_unknown_and_unidentified_ims(self):
        for files in ({}, {"index.html": ""}, {"city.crs": ""}, {"imsmanifest.xml": "<manifest>"}):
            with self.subTest(files=files):
                self.assertEqual(parse_package(files), ParseFailure("DETECTION"))

    def test_detection_precedence(self):
        result = parse_package({**AICC, "cmi5.xml": "bad", "imsmanifest.xml": manifest(ITEM, RESOURCE)})
        self.assertIsInstance(result, ModuleMetadata)
        self.assertEqual(result.module_type, "SCORM_12")
        self.assertEqual(parse_package({**AICC, "cmi5.xml": "bad"}), ParseFailure("PARSE"))
        self.assertEqual(parse_package({**AICC, "tincan.xml": "bad"}).module_type, "AICC")

    def test_xml_rejects_doctype_and_excess_depth(self):
        for source in (
            "<!DOCTYPE courseStructure><courseStructure><course/></courseStructure>",
            "<courseStructure><course>" + "<node>" * 127 + "</node>" * 127 +
            "</course></courseStructure>",
        ):
            self.assertEqual(parse_package({"cmi5.xml": source}), ParseFailure("PARSE"))

    def test_malformed_course_xml(self):
        for name in ("tincan.xml", "cmi5.xml"):
            self.assertEqual(parse_package({name: "<broken>"}), ParseFailure("PARSE"))

    def test_scorm_external_metadata_and_marker(self):
        source = manifest(ITEM, RESOURCE, metadata="<adl:location>lom/info.xml</adl:location>")
        files = {
            "imsmanifest.xml": source,
            "xAPI.js": "",
            "lom/info.xml": """<lom>
              <general><description><string>North &amp; South</string></description></general>
              <technical><duration><duration>PT2M0.25S</duration></duration></technical>
            </lom>""",
        }
        result = parse_package(files)
        self.assertEqual(result.duration_seconds, 120.25)
        self.assertEqual(result.description, "North & South")
        self.assertTrue(result.xapi_enabled)
        self.assertEqual(parse_package(files | {"lom/info.xml": "<bad>"}), ParseFailure("PARSE"))

    def test_scorm12_preserves_zero_and_identifier_keys(self):
        item = ITEM.replace("/>", """>
            <adl:masteryscore>0</adl:masteryscore>
            <adl:timelimitaction>exit,message</adl:timelimitaction>
            </item>""")
        result = parse_package({"imsmanifest.xml": manifest(item, RESOURCE)})
        self.assertIsInstance(result.details, Scorm12Details)
        self.assertEqual(result.details.time_limit_actions["item_1"], "exit,message")
        self.assertEqual(result.to_dict()["details"]["masteryScores"], {"item_1": 0})
        self.assertNotIn("timeLimitActions", parse_package(
            {"imsmanifest.xml": manifest(ITEM, RESOURCE)}).to_dict()["details"])

    def test_scorm_sibling_before_descendant(self):
        items = '<item identifier="unit">' + ITEM + '</item><item identifier="quiz" identifierref="b"/>'
        resources = RESOURCE + '<resource identifier="b" adl:scormtype="sco" href="quiz.html"/>'
        result = parse_package({"imsmanifest.xml": manifest(items, resources)})
        self.assertEqual(result.launch_url, "quiz.html")
        self.assertTrue(result.multiple_launchable_units)

    def test_recoverable_diagnostics_preserve_duplicates_and_severity(self):
        items = ITEM + '<item identifierref="missing"/><item identifierref="another"/>'
        resources = RESOURCE + '<resource identifier="unused"/>'
        result = parse_package({"imsmanifest.xml": manifest(items, resources)})
        self.assertEqual(result.launch_url, "map.html")
        self.assertEqual(result.errors, ["SCORM12_MISSING_RESOURCE_REF"] * 2)
        self.assertEqual(result.warnings, ["ORPHANED_RESOURCE"])
        self.assertEqual(result.diagnostics[-1],
                         Diagnostic("ORPHANED_RESOURCE", "WARNING", "imsmanifest.xml"))
        self.assertEqual(json.loads(json.dumps(result.to_dict()))["errors"], result.errors)

    def test_scorm2004_sequencing_and_navigation(self):
        item = ITEM.replace("/>", """>
            <completionThreshold completedByMeasure="false" minProgressMeasure="0.7" progressWeight="0"/>
            <sequencing>
              <rollupRules><rollupRule><rollupAction action="satisfied"/></rollupRule></rollupRules>
              <objectives><primaryObjective objectiveID="score"/></objectives>
            </sequencing>
            <presentation><navigationInterface><hideLMSUI>previous</hideLMSUI></navigationInterface>
            </presentation></item>""")
        result = parse_package({"imsmanifest.xml": manifest(item, RESOURCE, "2004 4th Edition")})
        self.assertIsInstance(result.details, Scorm2004Details)
        self.assertEqual(result.details.sequencing_level, "FULL")
        self.assertEqual(result.details.primary_objectives["item_1"], "score")
        self.assertEqual(result.details.hidden_navigation["item_1"], ["previous"])
        self.assertEqual(result.details.rollup_actions["item_1"], ["satisfied"])
        self.assertEqual(result.details.completion_thresholds["item_1"],
                         CompletionThreshold(False, 0.7, 0))

    def test_cmi5_nested_aus_and_context_scope(self):
        result = parse_package({"cmi5.xml": """<courseStructure><course id="course">
            <title><langstring>Atlas</langstring></title>
            <contextTemplate><custom_field>global</custom_field></contextTemplate></course>
            <block><au id="lesson_one" masteryScore="0" moveOn="CompletedOrPassed">
            <url>one.html</url><contextTemplate><unit>one</unit></contextTemplate>
            </au><au id="lesson_two"><url>two.html</url></au></block></courseStructure>"""})
        self.assertIsInstance(result.details, Cmi5Details)
        self.assertEqual(result.details.unit_ids, ["lesson_one", "lesson_two"])
        self.assertEqual(result.details.move_on, {"lesson_one": "COMPLETED_OR_PASSED"})
        self.assertEqual(result.details.mastery_scores, {"lesson_one": 0})
        self.assertEqual(result.details.unit_context_templates, {"lesson_one": {"unit": "one"}})
        self.assertEqual(result.to_dict()["details"]["courseContextTemplate"], {"custom_field": "global"})

    def test_tincan_uses_first_launch_and_scoped_extensions(self):
        result = parse_package({"tincan.xml": """<tincan xmlns:e="https://elearnkit.dev/ns/tincan">
            <activities><activity id="first" type="course">
            <name>First</name><launch lang="en">a.html</launch><launch lang="en">b.html</launch>
            <extensions><extension key="urn:wrong">foreign</extension></extensions>
            <e:extensions><e:extension key="urn:level"> basic </e:extension></e:extensions>
            </activity><activity id="second"/></activities></tincan>"""})
        self.assertIsInstance(result.details, TinCanDetails)
        self.assertEqual(result.launch_url, "a.html")
        self.assertEqual(result.details.localized_launches, {"en": "b.html"})
        self.assertEqual(result.details.extensions, {"urn:level": "basic"})

    def test_missing_launch_has_structured_error(self):
        result = parse_package({"tincan.xml": """<tincan><activities>
            <activity id="first"><name>Atlas</name></activity>
            <activity id="second"><launch>other.html</launch></activity>
            </activities></tincan>"""})
        self.assertIsInstance(result, ParseFailure)
        self.assertEqual(result.error, "PARSE")
        self.assertEqual(result.to_dict()["diagnostics"], [
            {"code": "XAPI_MISSING_LAUNCH_URL", "location": "tincan.xml", "severity": "ERROR"}
        ])

    def test_aicc_join_order_csv_and_postfix(self):
        result = parse_package(AICC)
        self.assertIsInstance(result.details, AiccDetails)
        self.assertEqual(result.details.unit_ids, ["A", "B", "C"])
        self.assertEqual(result.launch_url, "b.html")
        self.assertEqual(result.description, 'Choose a city, then "Start"')
        self.assertEqual(result.details.prerequisites, [
            AiccPrerequisite("B", ["A", "NOT", "C", "A", "AND", "OR"], ["C"])
        ])

    def test_aicc_keeps_unit_and_prerequisite_order_independent(self):
        course = AICC | {
            "city.au": "system_id,file_name\nC,c.html\nA,a.html\nB,b.html",
            "city.cst": "block,member,prerequisites\nROOT,B,A\nsection,C,B",
        }
        result = parse_package(course)
        self.assertEqual(result.launch_url, "b.html")
        self.assertEqual(result.details.unit_ids, ["C", "A", "B"])
        self.assertEqual(result.details.prerequisites, [
            AiccPrerequisite("B", ["A"], []),
            AiccPrerequisite("C", ["B"], []),
        ])

    def test_aicc_invalid_expressions(self):
        for rule in ("A *B", "A |", "A AND OR B", "(A", "A)", "!", "**A", "A B", "A()"):
            with self.subTest(rule=rule):
                files = AICC | {"city.cst": f"block,member,prerequisites\nROOT,C,{rule}"}
                self.assertEqual(parse_package(files), ParseFailure("PARSE"))

    def test_aicc_failure_uses_actual_file_name(self):
        result = parse_package(AICC | {"city.CRS": "[Course]\nCourse_ID=atlas"})
        self.assertEqual(result.diagnostics, [Diagnostic("AICC_MISSING_TITLE", "ERROR", "city.CRS")])

    def test_direct_assets_and_untyped_launches_are_not_scos(self):
        for kind in ('adl:scormtype="asset"', ''):
            with self.subTest(kind=kind):
                resources = f'<resource identifier="page" {kind} href="start.html"/>' + RESOURCE
                items = '<item identifier="start" identifierref="page"/>' + ITEM
                result = parse_package({"imsmanifest.xml": manifest(items, resources)})
                self.assertEqual(result.launch_url, "start.html")
                self.assertFalse(result.multiple_launchable_units)
                self.assertEqual(result.diagnostics, [])

    def test_legacy_identifier_and_reference_whitespace(self):
        item = '<item identifier=" one  " identifierref=" map "><masteryscore>75</masteryscore></item>'
        resource = RESOURCE.replace('"map"', '"   map  "')
        source = manifest(item, resource).replace('default="main"', 'default=" main"')
        source = source.replace('identifier="lesson"', 'identifier="  lesson  "')
        result = parse_package({"imsmanifest.xml": source})
        self.assertEqual(result.errors, ["SCORM12_MISSING_LAUNCH_URL"])
        source = source.replace('identifierref=" map "', 'identifierref="   map  "')
        result = parse_package({"imsmanifest.xml": source})
        self.assertEqual(result.identifier, "  lesson  ")
        self.assertEqual(result.details.mastery_scores, {" one  ": 75})
        self.assertEqual(result.launch_url, "map.html")
        self.assertEqual([d.code for d in result.diagnostics], ["SCORM12_INVALID_DEFAULT_ORG"])

    def test_cam_and_unambiguous_root_namespace(self):
        source = manifest(ITEM, RESOURCE).replace("<schemaversion>1.2</schemaversion>", "")
        for value in (manifest(ITEM, RESOURCE, "cam 1.3"),
                      source.replace("urn:adl", "http://www.adlnet.org/xsd/adlcp_v1p2")):
            result = parse_package({"imsmanifest.xml": value})
            self.assertEqual(result.edition, "SCORM_2004_2ND_EDITION")
        for value in (source.replace("urn:adl", "http://www.adlnet.org/xsd/adlcp_v1p3"),
                      source.replace("<metadata>", '<metadata xmlns:ns="http://www.adlnet.org/xsd/adlcp_v1p2">')):
            self.assertEqual(parse_package({"imsmanifest.xml": value}), ParseFailure("DETECTION"))

    def test_resource_completion_scores(self):
        resource = RESOURCE.replace(
            "/>", "><metadata><adl:location>unit.xml</adl:location></metadata></resource>"
        )
        files = {"imsmanifest.xml": manifest(ITEM, resource, "2004")}
        self.assertIsInstance(parse_package(files), ModuleMetadata)
        for behavior in (
            "<BEHAVIOR><thresholdscoreforcompletion>NaN</thresholdscoreforcompletion></BEHAVIOR>",
            '<behavior thresholdScoreForCompletion="NaN"/>',
        ):
            files["unit.xml"] = (
                f"<lom><technical><scormenginepackageproperties>{behavior}"
                "</scormenginepackageproperties></technical></lom>"
            )
            self.assertEqual(parse_package(files), ParseFailure("PARSE"))
            self.assertEqual(json.loads(parse_package_json(files))["error"], "PARSE")

    def test_repeated_completion_scores(self):
        def score(value):
            return f"<thresholdScoreForCompletion>{value}</thresholdScoreForCompletion>"

        for separator in ("", "</behavior><behavior>"):
            for first, last in [("0.1", "bad"), ("bad", "0.2"), ("0.1", "0.2"), ("0.1", "")]:
                with self.subTest(separator=separator, first=first, last=last):
                    lom = f"""<lom><technical><ScormEnginePackageProperties>
                        <behavior>{score(first)}{separator}{score(last)}</behavior>
                        </ScormEnginePackageProperties></technical></lom>"""
                    files = {"imsmanifest.xml": manifest(ITEM, RESOURCE, "2004", lom)}
                    full = json.loads(parse_package_json(files))
                    if "bad" in (first, last):
                        self.assertEqual(parse_package(files), ParseFailure("PARSE"))
                        self.assertEqual(full["error"], "PARSE")
                    else:
                        metadata = full["metadata"]["manifest"]["metadata"]
                        props = metadata["lom"]["technical"]["packageProperties"]
                        value = props["behavior"]["thresholdScoreForCompletion"]
                        self.assertEqual(value, 0.2 if last else None)

    def test_completion_threshold_defaults(self):
        for xml, expected in (
            ("<completionThreshold/>", CompletionThreshold(False, 1, 1)),
            ('<completionThreshold progressWeight="0.5"/>', CompletionThreshold(False, 1, 0.5)),
            ('<completionThreshold minProgressMeasure="0"/>', CompletionThreshold(False, 0, 1)),
            ('<completionThreshold xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
             'xsi:type="decimal">0.7</completionThreshold>', CompletionThreshold(True, 0.7, 1)),
            ("<completionThreshold>0.4</completionThreshold>", CompletionThreshold(True, 0.4, 1)),
        ):
            with self.subTest(xml=xml):
                item = ITEM.replace("/>", ">" + xml + "</item>")
                result = parse_package({"imsmanifest.xml": manifest(item, RESOURCE, "2004 4th Edition")})
                self.assertEqual(result.details.completion_thresholds["item_1"], expected)

    def test_aicc_multiline_description_fallback(self):
        files = AICC | {"city.CRS": AICC["city.CRS"] +
                        "\n[Course_Description]\nAbout\n\nMaps\n[Other]\nEnd"}
        self.assertEqual(parse_package(files).description, 'Choose a city, then "Start"')
        files["city.des"] = "system_id,description\nB,"
        self.assertEqual(parse_package(files).description, "About\n\nMaps")

    def test_scorm2004_fallback_requires_organization_id(self):
        source = manifest(ITEM, RESOURCE, "2004 3rd Edition")
        invalid = source.replace('identifier="main"', "")
        self.assertEqual(parse_package({"imsmanifest.xml": invalid}), ParseFailure("PARSE"))
        other = source.replace('identifier="main"', 'identifier="backup"')
        result = parse_package({"imsmanifest.xml": other})
        self.assertEqual(result.launch_url, "map.html")
        self.assertEqual(result.errors, ["SCORM2004_INVALID_DEFAULT_ORG"])

    def test_scorm_xml_booleans(self):
        for flag in ('1', ' true ', 'true'):
            item = ITEM.replace("/>", f'><completionThreshold completedByMeasure="{flag}"/></item>')
            result = parse_package({"imsmanifest.xml": manifest(item, RESOURCE, "2004 4th Edition")})
            self.assertTrue(result.details.completion_thresholds["item_1"].completed_by_measure)
        for control in ('controlMode choice="0"', 'deliveryControls tracked=" 0 "',
                        'randomizationControls reorderChildren="1"'):
            item = ITEM.replace("/>", f'><sequencing><{control}/></sequencing></item>')
            result = parse_package({"imsmanifest.xml": manifest(item, RESOURCE, "2004")})
            self.assertEqual(result.details.sequencing_level, "FULL")

    def test_scorm_duplicate_item_ids_only_report_blank_launch(self):
        items = ITEM + '<item identifier=" item_1 " identifierref="blank"/>'
        resources = RESOURCE + '<resource identifier="blank" adl:scormtype="sco" href=" "/>'
        result = parse_package({"imsmanifest.xml": manifest(items, resources)})
        self.assertEqual(result.errors, ["SCORM12_MISSING_LAUNCH_URL"])
        self.assertEqual(result.launch_url, "map.html")

    def test_unsupported_scorm_values_do_not_enter_sparse_maps(self):
        item = ITEM.replace("/>", """><masteryscore>101</masteryscore>
            <timelimitaction>end</timelimitaction></item>""")
        result = parse_package({"imsmanifest.xml": manifest(item, RESOURCE)})
        self.assertEqual(result.details, Scorm12Details())
        item = ITEM.replace("/>", """><sequencing><rollupRules><rollupRule>
            <rollupAction action="end"/></rollupRule></rollupRules></sequencing>
            <presentation><navigationInterface><hideLMSUI>start</hideLMSUI></navigationInterface>
            </presentation></item>""")
        result = parse_package({"imsmanifest.xml": manifest(item, RESOURCE, "2004")})
        self.assertEqual(result.details, Scorm2004Details("FULL"))

    def test_missing_identifiers_prevent_invalid_metadata(self):
        for name, source in (
            ("imsmanifest.xml", manifest(ITEM, RESOURCE).replace('identifier="lesson"', "")),
            ("cmi5.xml", '<courseStructure><course><title><langstring>Name</langstring></title>'
             '</course><au id="one"><url>one.html</url></au></courseStructure>'),
            ("tincan.xml", '<tincan><activities><activity id="one"><name>One</name>'
             '<launch>one.html</launch></activity></activities></tincan>'),
            ("tincan.xml", '<tincan><activities><activity id="one" type="course"><name>One</name>'
             '<launch>one.html</launch></activity><activity/></activities></tincan>'),
        ):
            with self.subTest(source=source):
                self.assertEqual(parse_package({name: source}), ParseFailure("PARSE"))

    def test_relative_lom_path(self):
        source = manifest(ITEM, RESOURCE, metadata="<location>./other/../lom/info.xml</location>")
        result = parse_package({"imsmanifest.xml": source, "lom/info.xml":
            "<lom><general><description><string>Text</string></description></general></lom>"})
        self.assertEqual(result.description, "Text")

    def test_foreign_cmi5_names_do_not_replace_core_metadata(self):
        source = """<courseStructure xmlns="urn:cmi5" xmlns:v="urn:vendor">
          <course id="course"><title><langstring>Test</langstring></title><v:au/></course>
          <v:metadata><au id="child"/></v:metadata><au xmlns="" id="outside"/>
          <au id="real" v:id="other" masteryScore="1.1" moveOn="Later">
            <v:url>other</v:url><url>real.html</url>
          </au></courseStructure>"""
        result = parse_package({"cmi5.xml": source})
        self.assertEqual(result.launch_url, "real.html")
        self.assertEqual(result.details, Cmi5Details(["real"], None))

    def test_reject_missing_au_for_prerequisite(self):
        course = AICC | {"city.cst": AICC["city.cst"] + "\nsection,Z,A"}
        self.assertEqual(parse_package(course), ParseFailure("PARSE"))

    def test_projection_sorts_manual_diagnostics_without_mutation(self):
        issues = [Diagnostic("ORPHANED_RESOURCE", "WARNING", "imsmanifest.xml"),
                  Diagnostic("SCORM12_MISSING_RESOURCE_REF", "ERROR", "imsmanifest.xml"),
                  Diagnostic("DUPLICATE_IDENTIFIER", "ERROR", "imsmanifest.xml")]
        result = ParseFailure("PARSE", diagnostics=issues)
        projection = result.to_dict()
        self.assertEqual(projection["errors"], ["DUPLICATE_IDENTIFIER", "SCORM12_MISSING_RESOURCE_REF"])
        self.assertEqual([d["code"] for d in projection["diagnostics"]],
                         projection["errors"] + projection["warnings"])
        self.assertEqual(issues[0].severity, "WARNING")
