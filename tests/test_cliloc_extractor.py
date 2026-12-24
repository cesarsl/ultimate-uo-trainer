"""Tests for read-only Stealth metadata captures."""

import io
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from scripts.cliloc_extractor import capture, main


class ClilocExtractorTests(unittest.TestCase):
    """Keep observed art types, Cliloc IDs, and parameters distinct."""

    def test_capture_deduplicates_lookups_but_preserves_tooltip_rows(self):
        """Explicit and observed IDs share lookups, not tooltip records."""
        client = Mock()
        client.GetType.return_value = 0x0B5E
        client.GetTooltipRec.return_value = [
            {"Cliloc_ID": 1022910},
            {"Cliloc_ID": 1060639, "Params": ["45", "50"]},
            {"Cliloc_ID": 1060639, "Params": ["39", "50"]},
        ]
        client.GetClilocByID.side_effect = ["foot stool", "", "durability"]

        snapshot = capture(client, [0x40000001, 0x40000001], [1044351, 1022910])

        self.assertEqual(snapshot, {
            "items": [{
                "serial": "0x40000001",
                "type_id": "0x0B5E",
                "tooltips": [
                    {"id": 1022910, "params": []},
                    {"id": 1060639, "params": ["45", "50"]},
                    {"id": 1060639, "params": ["39", "50"]},
                ],
            }],
            "clilocs": {
                "1022910": "foot stool",
                "1044351": None,
                "1060639": "durability",
            },
        })
        self.assertEqual(client.mock_calls, [
            call.GetType(0x40000001),
            call.GetTooltipRec(0x40000001),
            call.GetClilocByID(1022910, []),
            call.GetClilocByID(1044351, []),
            call.GetClilocByID(1060639, []),
        ])

    def test_stealth_launcher_arguments_start_item_picker(self):
        """Stealth's injected script path and token are not user CLI options."""
        script = Path(__file__).resolve().parents[1] / "scripts/cliloc_extractor.py"
        client = Mock()
        client.IsContainer.return_value = False
        client.WaitForClientTargetResponse.return_value = True
        client.ClientTargetResponse.return_value = {"ID": 0x40000001}
        client.GetType.return_value = 0x0B5E
        client.GetTooltipRec.return_value = [
            SimpleNamespace(Cliloc_ID=1022910, params=("2",)),
        ]
        client.GetClilocByID.return_value = "foot stool"
        stdout = io.StringIO()

        with patch.dict("sys.modules", {"stealth": client}), patch(
            "sys.argv", ["stealth-launcher", str(script), "37491"]
        ), patch("sys.stdout", stdout), patch("sys.stderr", io.StringIO()):
            main()

        client.ClientRequestObjectTarget.assert_called_once_with()
        item = json.loads(stdout.getvalue())["items"][0]
        self.assertEqual(item["type_id"], "0x0B5E")
        self.assertEqual(item["tooltips"], [{"id": 1022910, "params": ["2"]}])
        client.GetClilocByID.assert_called_once_with(1022910, [])

    def test_unknown_tooltip_shape_does_not_hide_art_id(self):
        """Report unfamiliar fields and keep capturing readable tooltip rows."""
        client = Mock()
        client.GetType.return_value = 0x0B5E
        client.GetTooltipRec.return_value = [
            SimpleNamespace(UnknownID=1022910, Params=[]),
            SimpleNamespace(ClilocID=1060639, Params=("45", "50")),
        ]
        client.GetClilocByID.side_effect = RuntimeError("no translation available")

        snapshot = capture(client, [0x40000001], [])

        item = snapshot["items"][0]
        self.assertEqual(item["type_id"], "0x0B5E")
        self.assertEqual(item["tooltips"], [{"id": 1060639, "params": ["45", "50"]}])
        self.assertIn("UnknownID", item["tooltip_warnings"][0])
        self.assertIsNone(snapshot["clilocs"]["1060639"])
        self.assertEqual(
            snapshot["cliloc_warnings"]["1060639"], "no translation available"
        )

    def test_unknown_item_has_no_art_id(self):
        """Refuse to emit a placeholder type ID for an unknown serial."""
        client = Mock()
        client.GetType.return_value = 0

        with self.assertRaisesRegex(ValueError, "No item type returned"):
            capture(client, [0x40000001], [])

        client.GetTooltipRec.assert_not_called()

    def test_container_scan_includes_first_match_and_propagates_disconnect(self):
        """Include single FindTypeEx match and do not swallow ConnectionError."""
        from scripts.cliloc_extractor import _container_items

        client = Mock()
        client.IsContainer.return_value = True
        client.FindTypeEx.return_value = 0x40000009
        client.GetFindedList.return_value = []
        self.assertEqual(_container_items(client, 0xCAFE), [0x40000009])

        client.GetType.return_value = 0x0B5E
        client.GetTooltipRec.return_value = [{"Cliloc_ID": 1022910}]
        client.GetClilocByID.side_effect = ConnectionError("lost socket")
        with self.assertRaises(ConnectionError):
            capture(client, [0x40000009], [])
