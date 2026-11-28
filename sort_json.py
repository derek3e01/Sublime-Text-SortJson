import json
import math
from decimal import Decimal, InvalidOperation
import re
import sublime
import sublime_plugin

_TOKEN_RE = re.compile(
	r'"(?:\\.|[^"\\])*"'       # Double-quoted JSON string
	r"|//[^\r\n]*"              # Single-line comment
	r"|/\*[\s\S]*?\*/"          # Multi-line block comment
	r"|[\{\}\[\]:,]"            # Structural punctuation
)


def _strip_jsonc(raw_text):
	"""Remove // and /* */ comments plus trailing commas while preserving strings."""
	def _replace_comment(match):
		token = match.group(0)
		if token.startswith('"'):
			return token
		return re.sub(r"[^\r\n]", " ", token)

	no_comments = re.sub(
		r'"(?:\\.|[^"\\])*"|//[^\r\n]*|/\*[\s\S]*?\*/',
		_replace_comment,
		raw_text,
	)

	def _replace_trailing_comma(match):
		token = match.group(0)
		if token.startswith('"'):
			return token
		previous = match.start() - 1
		while previous >= 0 and no_comments[previous] in " \t\r\n":
			previous -= 1
		if previous < 0 or no_comments[previous] in "[{,:":
			return token  # An empty or missing element is not a trailing comma.
		return " "  # Keep parse error offsets aligned with the original input.

	return re.sub(
		r'"(?:\\.|[^"\\])*"|,(?=\s*[\}\]])',
		_replace_trailing_comma,
		no_comments,
	)


class _CommentedList(list):
	"""A list whose per-element comments follow elements when it is sorted."""
	def __init__(self, values=(), comments=(), header=(), footer=()):
		super().__init__(values)
		self._comments = list(comments)
		self._header = list(header)
		self._footer = list(footer)

	def sort(self, *args, **kwargs):
		entries = list(zip(self, self._comments))
		key = kwargs.pop("key", None)
		if key is None:
			entries.sort(*args, **kwargs)
		else:
			entries.sort(*args, key=lambda entry: key(entry[0]), **kwargs)
		self[:] = [entry[0] for entry in entries]
		self._comments[:] = [entry[1] for entry in entries]


class _CommentedDict(dict):
	"""A dictionary retaining comments and footer trivia for each member."""
	def __init__(self, *args, comments=None, header=(), footer=(), **kwargs):
		super().__init__(*args, **kwargs)
		self._comments = comments or {}
		self._header = list(header)
		self._footer = list(footer)


class _JsoncParser:
	"""Small dependency-free JSONC parser retaining sortable entry trivia."""
	def __init__(self, text):
		self.text = text
		self.pos = 0

	def parse(self):
		self._trivia()
		value = self._value()
		self._trivia()
		if self.pos != len(self.text):
			raise json.JSONDecodeError("Extra data", self.text, self.pos)
		return value

	def _trivia(self):
		comments = []
		while self.pos < len(self.text):
			if self.text[self.pos].isspace():
				self.pos += 1
				continue
			if self.text.startswith("//", self.pos):
				end = self.text.find("\n", self.pos)
				end = len(self.text) if end < 0 else end
				comments.append(self.text[self.pos:end])
				self.pos = end
				continue
			if self.text.startswith("/*", self.pos):
				end = self.text.find("*/", self.pos + 2)
				if end < 0:
					raise json.JSONDecodeError("Unterminated comment", self.text, self.pos)
				comments.append(self.text[self.pos:end + 2])
				self.pos = end + 2
				continue
			break
		return comments

	def _value(self):
		if self.pos >= len(self.text):
			raise json.JSONDecodeError("Expecting value", self.text, self.pos)
		char = self.text[self.pos]
		if char == "{":
			return self._object()
		if char == "[":
			return self._array()
		if char == '"':
			return self._string()
		for literal, value in (("true", True), ("false", False), ("null", None)):
			if self.text.startswith(literal, self.pos):
				self.pos += len(literal)
				return value
		match = re.match(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", self.text[self.pos:])
		if not match:
			raise json.JSONDecodeError("Expecting value", self.text, self.pos)
		token = match.group(0)
		self.pos += len(token)
		return json.loads(token, parse_constant=_reject_constant, parse_float=_parse_finite_float)

	def _string(self):
		try:
			value, end = json.JSONDecoder().raw_decode(self.text, self.pos)
		except ValueError as exc:
			raise json.JSONDecodeError("Invalid string", self.text, self.pos) from exc
		if not isinstance(value, str):
			raise json.JSONDecodeError("Expecting property name", self.text, self.pos)
		self.pos = end
		return value

	def _array(self):
		self.pos += 1
		header = self._trivia()
		values, comments = [], []
		if self.pos < len(self.text) and self.text[self.pos] == "]":
			self.pos += 1
			return _CommentedList(values, comments, header=header)
		leading = header
		while True:
			values.append(self._value())
			trailing = self._trivia()
			comments.append([leading, trailing])
			if self.pos >= len(self.text) or self.text[self.pos] not in ",]":
				raise json.JSONDecodeError("Expecting ',' delimiter", self.text, self.pos)
			if self.text[self.pos] == "]":
				self.pos += 1
				return _CommentedList(values, comments)
			self.pos += 1
			between_start = self.pos
			leading = self._trivia()
			between = self.text[between_start:self.pos]
			comment_at = between.find("//")
			if comment_at >= 0 and "\n" not in between[:comment_at] and leading:
				comments[-1][1].append(leading.pop(0))
			if self.pos < len(self.text) and self.text[self.pos] == "]":
				self.pos += 1
				return _CommentedList(values, comments, footer=leading)

	def _object(self):
		self.pos += 1
		header = self._trivia()
		values, comments = _CommentedDict(header=header), {}
		if self.pos < len(self.text) and self.text[self.pos] == "}":
			self.pos += 1
			return values
		leading = header
		while True:
			if self.pos >= len(self.text) or self.text[self.pos] != '"':
				raise json.JSONDecodeError("Expecting property name", self.text, self.pos)
			key = self._string()
			self._trivia()
			if self.pos >= len(self.text) or self.text[self.pos] != ":":
				raise json.JSONDecodeError("Expecting ':' delimiter", self.text, self.pos)
			self.pos += 1
			self._trivia()
			values[key] = self._value()
			trailing = self._trivia()
			comments[key] = [leading, trailing]
			if self.pos >= len(self.text) or self.text[self.pos] not in ",}":
				raise json.JSONDecodeError("Expecting ',' delimiter", self.text, self.pos)
			if self.text[self.pos] == "}":
				self.pos += 1
				values._comments = comments
				return values
			self.pos += 1
			leading = self._trivia()
			if self.pos < len(self.text) and self.text[self.pos] == "}":
				self.pos += 1
				values._comments, values._footer = comments, leading
				return values


def _get_target_region(view):
	"""Use exactly one selection/cursor or reject an ambiguous command."""
	selections = view.sel()
	if len(selections) > 1:
		raise ValueError("Multiple selections or cursors are not supported. Keep just one and try again.")
	if selections and not selections[0].empty():
		return selections[0]
	return sublime.Region(0, view.size())


def _reject_constant(token):
	raise ValueError("{} is not a valid JSON number.".format(token))


def _parse_finite_float(token):
	"""Parse a JSON decimal exactly, rejecting values outside float range."""
	try:
		value = Decimal(token)
	except InvalidOperation:
		raise ValueError("{} is not a valid JSON number.".format(token)) from None
	# JSON accepts arbitrarily large decimals, but this package deliberately
	# bounds them to finite binary-float range for predictable formatting.
	if not value.is_finite() or not math.isfinite(float(value)):
		raise ValueError("Number {} is outside the supported finite float range.".format(token))
	return value


def _validate_numbers(value):
	"""Reject programmatic non-finite or out-of-range numeric values before output."""
	if isinstance(value, Decimal):
		if not value.is_finite() or not math.isfinite(float(value)):
			raise ValueError("Number {} is outside the supported finite float range.".format(value))
	elif isinstance(value, float) and not math.isfinite(value):
		raise ValueError("Number {} is outside the supported finite float range.".format(value))
	elif isinstance(value, dict):
		for child in value.values():
			_validate_numbers(child)
	elif isinstance(value, list):
		for child in value:
			_validate_numbers(child)


def _load_target(raw_text, target_path, expected_type=None, json_only=False):
	if json_only:
		document = json.loads(raw_text, parse_constant=_reject_constant, parse_float=_parse_finite_float)
		return document, _resolve_target_node(document, target_path, expected_type), False
	document = _JsoncParser(raw_text).parse()
	return document, _resolve_target_node(document, target_path, expected_type), bool(
		re.search(r"//|/\*|,\s*[}\]]", raw_text)
	)


def _format_comments(comments, indent, level):
	"""Render retained leading and trailing comments without changing ownership."""
	prefix = indent * level
	lines = []

	def append(group):
		for comment in group:
			if isinstance(comment, (list, tuple)):
				append(comment)
			else:
				for line in comment.splitlines() or [comment]:
					lines.append(prefix + line.strip())

	append(comments)
	return "\n".join(lines) + ("\n" if lines else "")


def _format_jsonc(value, indent, level=0):
	if isinstance(value, _CommentedList):
		if not value:
			return "[]"
		entries = []
		for item, comments in zip(value, value._comments):
			entries.append(_format_comments(comments, indent, level + 1) + indent * (level + 1) + _format_jsonc(item, indent, level + 1))
		return "[\n" + ",\n".join(entries) + "\n" + indent * level + "]"
	if isinstance(value, _CommentedDict):
		if not value:
			return "{}"
		entries = []
		for key, item in value.items():
			entries.append(_format_comments(value._comments.get(key, ()), indent, level + 1) + indent * (level + 1) + json.dumps(key, ensure_ascii=False) + ": " + _format_jsonc(item, indent, level + 1))
		return "{\n" + ",\n".join(entries) + "\n" + indent * level + "}"
	if isinstance(value, list):
		return "[]" if not value else "[\n" + ",\n".join(
			indent * (level + 1) + _format_jsonc(item, indent, level + 1) for item in value
		) + "\n" + indent * level + "]"
	if isinstance(value, dict):
		return "{}" if not value else "{\n" + ",\n".join(
			indent * (level + 1) + json.dumps(key, ensure_ascii=False) + ": "
			+ _format_jsonc(item, indent, level + 1) for key, item in value.items()
		) + "\n" + indent * level + "}"
	if isinstance(value, Decimal):
		return str(value)
	return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _format_document(document, view):
	_validate_numbers(document)
	settings = view.settings()
	indent = " " * settings.get("tab_size", 4) if settings.get("translate_tabs_to_spaces", False) else "\t"
	return _format_jsonc(document, indent)


def _run_sort(view, edit, label, target_path, expected_type, sort_target, json_only=False):
	"""Parse, sort, and format before performing a single buffer edit."""
	try:
		region = _get_target_region(view)
		document, target, converts_jsonc = _load_target(
			view.substr(region), target_path, expected_type, json_only
		)
		message = sort_target(target)
		formatted = _format_document(document, view)
	except json.JSONDecodeError as exc:
		sublime.error_message(
			"{}: Invalid {} at line {}, column {} ({}).".format(
				label, "JSON" if json_only else "JSON/JSONC", exc.lineno, exc.colno, exc.msg
			)
		)
		return
	except (ValueError, RecursionError) as exc:
		sublime.error_message("{}: {}".format(label, exc))
		return

	if converts_jsonc:
		selections = view.sel()
		scope = "the selected text" if selections and not selections[0].empty() else "the entire file"
		if not sublime.ok_cancel_dialog(
			"Sorting will reformat {} as JSONC. Comments move with their object members or array elements; "
			"trailing commas are removed. Continue?".format(scope),
			"Reformat and Sort",
		):
			return

	view.replace(edit, region, formatted)
	sublime.status_message(message)


_BARE_PATH_KEY_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")
_PATH_SEGMENT_RE = re.compile(r"[^.\[\]]+")
_PATH_INDEX_RE = re.compile(r"[0-9]+")
_PATH_DECODER = json.JSONDecoder()


def _append_path_segment(path, segment):
	"""Encode an exact object key or array index as an addressable path segment."""
	if isinstance(segment, int):
		return "{}[{}]".format(path, segment)
	if _BARE_PATH_KEY_RE.fullmatch(segment):
		return "{}.{}".format(path, segment) if path else segment
	return "{}[{}]".format(path, json.dumps(segment))


def _parse_path(path):
	"""Parse paths into (kind, value) segments; bare numeric segments are legacy."""
	if not path:
		return ()
	# Preserve legacy bare dot paths, including literal empty segments.
	if "[" not in path and "]" not in path:
		return tuple(("bare", part) for part in path.split("."))

	parts = []
	pos = 0

	def invalid():
		return ValueError('Invalid path at character {}: use [0] for an array index or ["key"] for an object key.'.format(pos + 1))

	def skip_whitespace():
		nonlocal pos
		while pos < len(path) and path[pos].isspace():
			pos += 1

	while pos < len(path):
		if path[pos] == "[":
			pos += 1
			skip_whitespace()
			if pos < len(path) and path[pos] == '"':
				try:
					key, pos = _PATH_DECODER.raw_decode(path, pos)
				except ValueError:
					raise invalid() from None
				parts.append(("key", key))
			else:
				match = _PATH_INDEX_RE.match(path, pos)
				if not match:
					raise invalid()
				parts.append(("index", int(match.group())))
				pos = match.end()
			skip_whitespace()
			if pos == len(path) or path[pos] != "]":
				raise invalid()
			pos += 1
		else:
			match = _PATH_SEGMENT_RE.match(path, pos)
			if not match:
				raise invalid()
			parts.append(("bare", match.group()))
			pos = match.end()

		if pos < len(path) and path[pos] == ".":
			pos += 1
			if not _PATH_SEGMENT_RE.match(path, pos):
				raise invalid()
		elif pos < len(path) and path[pos] != "[":
			raise invalid()

	return tuple(parts)


def _follow_path(data, parts):
	"""Traverse typed segments without confusing a quoted key with an index."""
	current = data
	for kind, segment in parts:
		if isinstance(current, dict) and kind != "index" and segment in current:
			current = current[segment]
		elif isinstance(current, list) and (kind == "index" or (kind == "bare" and segment.isdecimal())):
			idx = int(segment)
			if idx >= len(current):
				raise ValueError("Array index '{}' is out of range.".format(segment))
			current = current[idx]
		else:
			raise ValueError("Path segment '{}' not found in JSON structure.".format(segment))
	return current


def _cursor_stack(raw_text, cursor_offset):
	"""Track open containers and the current key or index within each."""
	stack = []
	for match in _TOKEN_RE.finditer(raw_text):
		if match.start() >= cursor_offset:
			break

		token = match.group(0)
		if token.startswith(("//", "/*")):
			continue
		if token == "{":
			stack.append(["object", None, True])
		elif token == "[":
			stack.append(["array", 0])
		elif token in ("}", "]"):
			if stack:
				stack.pop()
		elif stack:
			frame = stack[-1]
			if frame[0] == "array":
				if token == ",":
					frame[1] += 1
			elif token == ":":
				frame[2] = False
			elif token == ",":
				frame[1] = None
				frame[2] = True
			elif token.startswith('"') and frame[2]:
				try:
					frame[1] = json.loads(token)
				except ValueError:
					frame[1] = token[1:-1]
	return stack


def _path_to_container(stack, index):
	path = ""
	for frame in stack[:index]:
		if frame[1] is not None:
			path = _append_path_segment(path, frame[1])
	return path


def _detect_container_path_at_cursor(raw_text, cursor_offset):
	"""Find the path of the innermost containing array or object."""
	stack = _cursor_stack(raw_text, cursor_offset)
	return _path_to_container(stack, len(stack) - 1) if stack else ""


def _detect_array_path_at_cursor(raw_text, cursor_offset):
	"""Find the path of the innermost containing array."""
	stack = _cursor_stack(raw_text, cursor_offset)
	for index in range(len(stack) - 1, -1, -1):
		if stack[index][0] == "array":
			return _path_to_container(stack, index)
	return ""


def _resolve_target_node(data, target_path, expected_type=None):
	"""Traverse a path to locate the target container in place."""
	clean_path = (target_path or "").strip()
	current = _follow_path(data, _parse_path(clean_path))

	if expected_type is not None and not isinstance(current, expected_type):
		target_label = "'{}'".format(clean_path) if clean_path else "root"
		expected_name = "JSON array" if expected_type is list else "JSON object"
		raise ValueError(
			"Target at {} must be a {} (found {}).".format(
				target_label, expected_name, type(current).__name__
			)
		)

	return current


def _sort_object_keys_in_place(node, descending=False, recursive=True):
	"""Recursively or shallowly sort dictionary keys in place (Python 3.7+ preserves insertion order)."""
	if isinstance(node, dict):
		sorted_items = sorted(
			node.items(),
			key=lambda kv: kv[0].lower(),
			reverse=bool(descending),
		)
		comments = getattr(node, "_comments", None)
		if comments is not None:
			comments = {key: comments.get(key, ([], [])) for key, _ in sorted_items}
		node.clear()
		for k, v in sorted_items:
			if recursive:
				_sort_object_keys_in_place(v, descending=descending, recursive=True)
			node[k] = v
		if comments is not None:
			node._comments = comments
	elif isinstance(node, list) and recursive:
		for item in node:
			_sort_object_keys_in_place(item, descending=descending, recursive=True)


def _collect_object_keys(items, max_depth=3):
	"""Collect unique addressable paths and sample values across array objects."""
	key_samples = {}
	key_order = []

	def _walk(node, prefix, depth):
		if depth > max_depth:
			return
		if isinstance(node, dict):
			children = node.items()
		elif isinstance(node, list):
			children = enumerate(node)
		else:
			return

		for key, value in children:
			full_key = _append_path_segment(prefix, key)
			if full_key not in key_samples:
				key_order.append(full_key)
				key_samples[full_key] = value
			elif key_samples[full_key] is None and value is not None:
				key_samples[full_key] = value

			if isinstance(value, (dict, list)):
				_walk(value, full_key, depth + 1)

	for entry in items:
		if isinstance(entry, dict):
			_walk(entry, "", 1)

	return [(k, key_samples[k]) for k in key_order]


def _format_sample_annotation(sample_val):
	"""Build a concise type and sample preview string for ListInputItem."""
	if sample_val is None:
		return "null"
	if isinstance(sample_val, bool):
		return "bool (e.g., {})".format("true" if sample_val else "false")
	if isinstance(sample_val, (int, float, Decimal)):
		return "number (e.g., {})".format(sample_val)
	if isinstance(sample_val, list):
		return "array [{} items]".format(len(sample_val))
	if isinstance(sample_val, dict):
		return "object {{{} keys}}".format(len(sample_val))
	text = str(sample_val)
	if len(text) > 28:
		text = text[:25] + "..."
	return 'string (e.g., "{}")'.format(text)


def _extract_sort_value(item, key_path):
	"""Return comparable keys without rounding integers or mixing value types."""
	if not isinstance(item, dict):
		return (4, "")

	parts = _parse_path(key_path) if isinstance(key_path, str) else key_path
	try:
		current = _follow_path(item, parts)
	except ValueError:
		return (4, "")

	if current is None:
		return (4, "")
	if isinstance(current, bool):
		return (0, int(current))
	if isinstance(current, (int, float, Decimal)):
		# Fraction compares integers and floats exactly without converting a huge
		# JSON integer to float (which can overflow or lose ordering precision).
		return (1, current)
	if isinstance(current, str):
		return (2, current.lower())
	return (3, _format_jsonc(_sort_keys_copy(current), "").lower())



def _sort_keys_copy(value):
	"""Copy compound sort values with deterministic key ordering."""
	if isinstance(value, dict):
		return {key: _sort_keys_copy(value[key]) for key in sorted(value)}
	if isinstance(value, list):
		return [_sort_keys_copy(item) for item in value]
	return value


class ArrayPathInputHandler(sublime_plugin.TextInputHandler):
	def __init__(self, view, detected_path="", json_only=False):
		self._view = view
		self._detected_path = detected_path
		self._json_only = json_only

	def name(self):
		return "array_path"

	def initial_text(self):
		return self._detected_path

	def initial_selection(self):
		if self._detected_path:
			return [(0, len(self._detected_path))]
		return []

	def placeholder(self):
		return "Target array path (leave empty for root array, e.g., data.items[0].rows)"

	def preview(self, text):
		clean = text.strip()
		return "Target array: {}".format(clean) if clean else "Target array: root ([...])"

	def next_input(self, args):
		if "property_key" not in args:
			return SortPropertyListInputHandler(self._view, args.get("array_path", ""), self._json_only)
		return None


class SortPropertyListInputHandler(sublime_plugin.ListInputHandler):
	def __init__(self, view, array_path="", json_only=False):
		self._view = view
		self._array_path = array_path
		self._json_only = json_only

	def name(self):
		return "property_key"

	def placeholder(self):
		return "Select or filter property key to sort by"

	def list_items(self):
		try:
			region = _get_target_region(self._view)
			_, target_list, _ = _load_target(
				self._view.substr(region), self._array_path, list, self._json_only
			)
			discovered = _collect_object_keys(target_list)
		except (ValueError, RecursionError) as exc:
			return [
				sublime.ListInputItem(
					text="",
					value="",
					details="Unable to inspect keys: {}".format(exc),
				)
			]

		if not discovered:
			return [
				sublime.ListInputItem(
					text="",
					value="",
					details="No object keys found in target array",
				)
			]

		items = []
		for key_name, sample_val in discovered:
			items.append(
				sublime.ListInputItem(
					text=key_name,
					value=key_name,
					annotation=_format_sample_annotation(sample_val),
				)
			)
		return items

	def validate(self, value):
		return bool(value and str(value).strip())

	def next_input(self, args):
		if "descending" not in args:
			return SortOrderInputHandler()
		return None


class SortOrderInputHandler(sublime_plugin.ListInputHandler):
	def name(self):
		return "descending"

	def list_items(self):
		return [
			sublime.ListInputItem("Ascending (A -> Z, 0 -> 9)", False),
			sublime.ListInputItem("Descending (Z -> A, 9 -> 0)", True),
		]


class ObjectPathInputHandler(sublime_plugin.TextInputHandler):
	def __init__(self, detected_path=""):
		self._detected_path = detected_path

	def name(self):
		return "target_path"

	def initial_text(self):
		return self._detected_path

	def initial_selection(self):
		if self._detected_path:
			return [(0, len(self._detected_path))]
		return []

	def placeholder(self):
		return "Target path (leave empty for entire JSON document, e.g., data.items[0].settings)"

	def preview(self, text):
		clean = text.strip()
		return "Target node: {}".format(clean) if clean else "Target node: root document"

	def next_input(self, args):
		if "recursive" not in args:
			return RecursiveKeysInputHandler()
		return None


class RecursiveKeysInputHandler(sublime_plugin.ListInputHandler):
	def name(self):
		return "recursive"

	def list_items(self):
		return [
			sublime.ListInputItem(
				"Recursive (sort all nested objects & objects inside arrays)",
				True,
			),
			sublime.ListInputItem(
				"Top-Level Only (sort only immediate keys of target object)",
				False,
			),
		]

	def next_input(self, args):
		if "descending" not in args:
			return SortOrderInputHandler()
		return None


class SortJsonCommand(sublime_plugin.TextCommand):
	def input(self, args):
		if "array_path" not in args:
			detected = ""
			selections = self.view.sel()
			if len(selections) == 1:
				primary_sel = selections[0]
				if primary_sel.empty():
					full_text = self.view.substr(sublime.Region(0, self.view.size()))
					detected = _detect_array_path_at_cursor(full_text, primary_sel.begin())
			return ArrayPathInputHandler(self.view, detected, args.get("json_only", False))
		if "property_key" not in args:
			return SortPropertyListInputHandler(self.view, args.get("array_path", ""), args.get("json_only", False))
		if "descending" not in args:
			return SortOrderInputHandler()
		return None

	def input_description(self):
		return "Sort JSON Array"

	def run(self, edit, property_key, descending=False, array_path="", json_only=False):
		clean_key = property_key.strip()
		if not clean_key:
			sublime.error_message("Sort JSON Array: Property key cannot be empty.")
			return

		def sort_target(target_list):
			key_parts = _parse_path(clean_key)
			target_list.sort(
				key=lambda item: _extract_sort_value(item, key_parts),
				reverse=bool(descending),
			)
			location = " at '{}'".format(array_path.strip()) if array_path.strip() else ""
			return "Sorted {} objects{} by '{}' ({})".format(
				len(target_list), location, clean_key, "descending" if descending else "ascending"
			)

		_run_sort(self.view, edit, "Sort JSON Array", array_path, list, sort_target, json_only)


class SortJsonArrayCommand(SortJsonCommand):
	"""Alias preserving backward compatibility for sort_json_array."""
	pass


class SortJsonObjectKeysCommand(sublime_plugin.TextCommand):
	def input(self, args):
		if "target_path" not in args:
			detected = ""
			selections = self.view.sel()
			if len(selections) == 1:
				primary_sel = selections[0]
				if primary_sel.empty():
					full_text = self.view.substr(sublime.Region(0, self.view.size()))
					detected = _detect_container_path_at_cursor(full_text, primary_sel.begin())
			return ObjectPathInputHandler(detected)
		if "recursive" not in args:
			return RecursiveKeysInputHandler()
		if "descending" not in args:
			return SortOrderInputHandler()
		return None

	def input_description(self):
		return "Sort JSON Object Keys"

	def run(self, edit, target_path="", recursive=True, descending=False, json_only=False):
		def sort_target(target_node):
			_sort_object_keys_in_place(
				target_node,
				descending=bool(descending),
				recursive=bool(recursive),
			)
			location = " at '{}'".format(target_path.strip()) if target_path.strip() else ""
			return "Sorted JSON object keys {}{} ({})".format(
				"recursively" if recursive else "top-level", location,
				"descending" if descending else "ascending",
			)

		_run_sort(
			self.view, edit, "Sort JSON Object Keys", target_path, None if recursive else dict, sort_target, json_only
		)
