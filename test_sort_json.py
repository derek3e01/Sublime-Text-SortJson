import importlib
import json
import sys
import types
import unittest
from decimal import Decimal


class Region:
	def __init__(self, begin, end=None):
		self._begin = begin
		self._end = begin if end is None else end

	def empty(self):
		return self._begin == self._end

	def begin(self):
		return self._begin


class SettingsView:
	def settings(self):
		return {"translate_tabs_to_spaces": True, "tab_size": 2}


def load_module():
	sublime = types.ModuleType("sublime")
	sublime.Region = Region
	sublime.error_message = lambda message: None
	sublime.status_message = lambda message: None
	sublime.ok_cancel_dialog = lambda message, button: True
	sublime.ListInputItem = lambda **kwargs: kwargs
	plugin = types.ModuleType("sublime_plugin")
	plugin.TextInputHandler = object
	plugin.ListInputHandler = object
	plugin.TextCommand = object
	sys.modules["sublime"] = sublime
	sys.modules["sublime_plugin"] = plugin
	sys.modules.pop("sort_json", None)
	return importlib.import_module("sort_json")


sort_json = load_module()


class JsoncAndNumberTests(unittest.TestCase):
	def format(self, value):
		return sort_json._format_document(value, SettingsView())

	def test_jsonc_array_comments_follow_sorted_entries(self):
		document = sort_json._JsoncParser('''[
			// two
			{"n": 2}, // two-tail
			// one
			{"n": 1},
		]''').parse()
		document.sort(key=lambda item: sort_json._extract_sort_value(item, "n"))
		formatted = self.format(document)
		self.assertLess(formatted.index("// one"), formatted.index('"n": 1'))
		self.assertLess(formatted.index("// two"), formatted.index('"n": 2'))
		self.assertIn("// two-tail", formatted)
		json.loads(sort_json._strip_jsonc(formatted))

	def test_jsonc_object_comments_follow_sorted_members(self):
		document = sort_json._JsoncParser('''{
			// bee
			"b": 2,
			// aye
			"a": 1
		}''').parse()
		sort_json._sort_object_keys_in_place(document)
		formatted = self.format(document)
		self.assertLess(formatted.index("// aye"), formatted.index('"a"'))
		self.assertLess(formatted.index("// bee"), formatted.index('"b"'))

	def test_comment_markers_inside_strings_are_not_comments(self):
		document = sort_json._JsoncParser('[{"n": 2, "text": "// not comment"}]').parse()
		self.assertEqual(document[0]["text"], "// not comment")

	def test_exact_decimal_mixed_with_large_integer(self):
		document = sort_json._JsoncParser('[{"n": 9007199254740993.0}, {"n": 9007199254740992}]').parse()
		document.sort(key=lambda item: sort_json._extract_sort_value(item, "n"))
		self.assertEqual(document[0]["n"], 9007199254740992)
		self.assertIsInstance(document[1]["n"], Decimal)
		self.assertIn("9007199254740993.0", self.format(document))

	def test_equal_integer_decimal_stable_and_descending(self):
		document = sort_json._JsoncParser('[{"id": "first", "n": 3}, {"id": "second", "n": 3.0}]').parse()
		document.sort(key=lambda item: sort_json._extract_sort_value(item, "n"), reverse=True)
		self.assertEqual([item["id"] for item in document], ["first", "second"])

	def test_nonfinite_and_overflow_are_rejected(self):
		for text in ("[NaN]", "[Infinity]", "[-Infinity]", "[1e999]"):
			with self.assertRaises(ValueError):
				sort_json._JsoncParser(text).parse()

	def test_format_rejects_programmatic_nonfinite_decimal(self):
		with self.assertRaises(ValueError):
			self.format([Decimal("NaN")])
		with self.assertRaises(ValueError):
			self.format([Decimal("1e999")])

	def test_aggregate_decimal_sort_value_is_comparable(self):
		key = sort_json._extract_sort_value({"x": {"n": Decimal("1.25")}}, "x")
		self.assertEqual(key[0], 3)
		self.assertIn("1.25", key[1])


class SelectionTests(unittest.TestCase):
	class View:
		def __init__(self, selections):
			self._selections = selections
		def sel(self):
			return self._selections
		def size(self):
			return 20

	def test_one_empty_caret_targets_document(self):
		region = sort_json._get_target_region(self.View([Region(4)]))
		self.assertEqual((region._begin, region._end), (0, 20))

	def test_multiple_carets_and_mixed_regions_are_rejected(self):
		for selections in ([Region(1), Region(2)], [Region(1), Region(3, 5)]):
			with self.assertRaises(ValueError):
				sort_json._get_target_region(self.View(selections))


if __name__ == "__main__":
	unittest.main()
