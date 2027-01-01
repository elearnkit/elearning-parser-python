import json
import unittest

from elearnkit_parser import parse_package_json


class FourthEditionTest(unittest.TestCase):
    def test_full_manifest_preserves_authored_attributes(self):
        source = """<manifest identifier="m" xmlns:imsss="http://www.imsglobal.org/xsd/imsss"
    xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_v1p3">
  <metadata><schemaversion>2004 4th Edition</schemaversion></metadata>
  <organizations default="o"><organization identifier="o"><title>Demo</title>
    <item identifier="a" identifierref="r">
      <adlcp:data><adlcp:map targetID="notes" readSharedData="0"/></adlcp:data>
      <imsss:sequencing>
        <imsss:sequencingRules><imsss:preConditionRule>
          <imsss:ruleConditions><imsss:ruleCondition condition="always"/></imsss:ruleConditions>
          <imsss:ruleAction action="skip"/>
        </imsss:preConditionRule></imsss:sequencingRules>
        <imsss:limitConditions attemptAbsoluteDurationLimit="P1M"/>
      </imsss:sequencing>
    </item>
  </organization></organizations>
  <resources><resource identifier="r" href="start.html" adlcp:scormType="sco"/></resources>
</manifest>"""
        full = json.loads(parse_package_json({"imsmanifest.xml": source}))
        org = full["metadata"]["manifest"]["organizations"]["organizationList"][0]
        item = org["items"][0]
        mapping = item["data"]["mapList"][0]
        self.assertIsNone(mapping["authoredWriteSharedData"])
        self.assertIs(mapping["effectiveWriteSharedData"], True)
        self.assertIs(mapping["authoredReadSharedData"], False)
        seq = item["sequencing"]
        group = seq["sequencingRules"]["preConditionRules"][0]["ruleConditions"]
        self.assertIsNone(group["authoredConditionCombination"])
        self.assertEqual("all", group["effectiveConditionCombination"])
        limits = seq["limitConditions"]
        self.assertEqual("P1M", limits["authoredAttemptAbsoluteDurationLimit"])
        self.assertEqual(0, limits["attemptAbsoluteDurationLimit"])
        self.assertNotIn("SEQUENCING_LIMIT_CONDITIONS", full["metadata"]["sequencingIndicators"])

    def test_threshold_groups_and_namespace_specific_maps(self):
        source = """<manifest identifier="m" xmlns="http://www.imsglobal.org/xsd/imscp_v1p1"
    xmlns:imsss="http://www.imsglobal.org/xsd/imsss"
    xmlns:adlseq="http://www.adlnet.org/xsd/adlseq_v1p3"
    xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_v1p3">
  <metadata><schemaversion>2004 4th Edition</schemaversion></metadata>
  <organizations default="o"><organization identifier="o"><title>Demo</title>
    <item identifier="a" identifierref="r">
      <adlcp:completionThreshold completedByMeasure="0" minProgressMeasure="0.50001"
          progressWeight="0.5000">0.9</adlcp:completionThreshold>
      <imsss:sequencing IDRef="s">
        <imsss:sequencingRules/>
        <imsss:objectives><imsss:primaryObjective objectiveID="p">
          <imsss:minNormalizedMeasure>-0.50000000000000001</imsss:minNormalizedMeasure>
          <imsss:mapInfo targetObjectiveID="urn:a%20b" readSatisfiedStatus="0"/>
        </imsss:primaryObjective></imsss:objectives>
        <adlseq:objectives><adlseq:objective objectiveID="p">
          <adlseq:mapInfo targetObjectiveID="urn:a%09b" writeRawScore="1"/>
        </adlseq:objective></adlseq:objectives>
      </imsss:sequencing>
    </item>
  </organization></organizations>
  <resources><resource identifier="r" type="webcontent" href="start.html" adlcp:scormType="sco"/></resources>
  <imsss:sequencingCollection><imsss:sequencing ID="s">
    <imsss:rollupRules objectiveMeasureWeight="0.50000000000000001"/>
  </imsss:sequencing></imsss:sequencingCollection>
</manifest>"""
        full = json.loads(parse_package_json({"imsmanifest.xml": source}))
        manifest = full["metadata"]["manifest"]
        item = manifest["organizations"]["organizationList"][0]["items"][0]
        threshold = item["completionThreshold"]
        self.assertIs(threshold["authoredCompletedByMeasure"], False)
        self.assertIs(threshold["completedByMeasure"], False)
        self.assertEqual("0.50001", threshold["authoredMinProgressMeasure"])
        self.assertEqual("0.5000", threshold["authoredProgressWeight"])
        self.assertEqual("0.9", threshold["authoredText"])
        seq = item["sequencing"]
        self.assertIsInstance(seq["sequencingRules"], dict)
        self.assertIsNone(seq["rollupRules"])
        definition = manifest["sequencingCollection"]["sequencingList"][0]
        self.assertEqual("0.50000000000000001", definition["rollupRules"]["authoredObjectiveMeasureWeight"])
        primary = seq["objectives"]["primaryObjective"]
        self.assertEqual("-0.50000000000000001", primary["authoredMinNormalizedMeasure"])
        base = primary["mapInfo"][0]
        adl = seq["adlObjectives"]["objectiveList"][0]["mapInfoList"][0]
        self.assertIs(base["readSatisfiedStatus"], False)
        self.assertIs(adl["writeRawScore"], True)
        self.assertNotEqual(base["authoredTargetObjectiveID"], adl["authoredTargetObjectiveID"])
