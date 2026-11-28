import json
import math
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


def _get_target_region(view):
	"""Use one selection or the whole buffer; never ignore extra regions."""
	selections = view.sel()
	if len(selections) > 1:
		raise ValueError("Multiple selections or cursors are not supported. Keep just one and try again.")
	if selections and not selections[0].empty():
		return selections[0]
	return sublime.Region(0, view.size())


def _reject_constant(token):
	raise ValueError("{} is not a valid JSON number.".format(token))


def _parse_finite_float(token):
	value = float(token)
	if not math.isfinite(value):
		raise ValueError("Number {} is outside the supported finite float range.".format(token))
	return value


def _load_target(raw_text, target_path, expected_type=None, json_only=False):
	source = raw_text if json_only else _strip_jsonc(raw_text)
	document = json.loads(source, parse_constant=_reject_constant, parse_float=_parse_finite_float)
	return document, _resolve_target_node(document, target_path, expected_type), source != raw_text


def _format_document(document, view):
	settings = view.settings()
	indent = " " * settings.get("tab_size", 4) if settings.get("translate_tabs_to_spaces", False) else "\t"
	return json.dumps(document, indent=indent, ensure_ascii=False, allow_nan=False)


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
			"Sorting will convert {} to plain JSON. It will remove comments and trailing commas "
			"and reformat that region, even outside the object or array being sorted. Continue?".format(scope),
			"Convert and Sort",
		):
			return

	view.replace(edit, region, formatted)
	sublime.status_message(message)


def _detect_container_path_at_cursor(raw_text, cursor_offset):
	"""Determine the dot-notated path to the innermost array or object enclosing cursor_offset."""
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
		elif token == ":":
			if stack and stack[-1][0] == "object":
				stack[-1][2] = False
		elif token == ",":
			if stack:
				if stack[-1][0] == "object":
					stack[-1][1] = None
					stack[-1][2] = True
				elif stack[-1][0] == "array":
					stack[-1][1] += 1
		elif token.startswith('"'):
			if stack and stack[-1][0] == "object" and stack[-1][2]:
				try:
					stack[-1][1] = json.loads(token)
				except ValueError:
					stack[-1][1] = token[1:-1]

	if not stack:
		return ""

	parts = []
	for frame in stack:
		if frame[0] == "object" and frame[1] is not None:
			parts.append(frame[1])
		elif frame[0] == "array":
			parts.append(str(frame[1]))
	return ".".join(parts)


def _detect_array_path_at_cursor(raw_text, cursor_offset):
	"""Determine the dot-notated path to the innermost array enclosing cursor_offset."""
	stack = []
	last_array_path = ""

	for match in _TOKEN_RE.finditer(raw_text):
		if match.start() >= cursor_offset:
			break

		token = match.group(0)
		if token.startswith(("//", "/*")):
			continue

		if token == "{":
			stack.append(["object", None, True])
		elif token == "[":
			parts = []
			for frame in stack:
				if frame[0] == "object" and frame[1] is not None:
					parts.append(frame[1])
				elif frame[0] == "array":
					parts.append(str(frame[1]))
			last_array_path = ".".join(parts)
			stack.append(["array", 0])
		elif token in ("}", "]"):
			if stack:
				stack.pop()
			last_array_path = _build_innermost_array_path(stack)
		elif token == ":":
			if stack and stack[-1][0] == "object":
				stack[-1][2] = False
		elif token == ",":
			if stack:
				if stack[-1][0] == "object":
					stack[-1][1] = None
					stack[-1][2] = True
				elif stack[-1][0] == "array":
					stack[-1][1] += 1
		elif token.startswith('"'):
			if stack and stack[-1][0] == "object" and stack[-1][2]:
				try:
					stack[-1][1] = json.loads(token)
				except ValueError:
					stack[-1][1] = token[1:-1]

	if any(frame[0] == "array" for frame in stack):
		return last_array_path
	return ""


def _build_innermost_array_path(stack):
	"""Return the dot-notated path of the deepest open array in stack."""
	deepest_array_idx = -1
	for idx, frame in enumerate(stack):
		if frame[0] == "array":
			deepest_array_idx = idx

	if deepest_array_idx == -1:
		return ""

	parts = []
	for frame in stack[:deepest_array_idx]:
		if frame[0] == "object" and frame[1] is not None:
			parts.append(frame[1])
		elif frame[0] == "array":
			parts.append(str(frame[1]))
	return ".".join(parts)


def _resolve_target_node(data, target_path, expected_type=None):
	"""Traverse dot-notated keys/indices to locate the target container in place."""
	current = data
	clean_path = (target_path or "").strip()

	if clean_path:
		for part in clean_path.split("."):
			if isinstance(current, dict) and part in current:
				current = current[part]
			elif isinstance(current, list) and part.isdigit():
				idx = int(part)
				if 0 <= idx < len(current):
					current = current[idx]
				else:
					raise ValueError("Array index '{}' is out of range.".format(part))
			else:
				raise ValueError("Path segment '{}' not found in JSON structure.".format(part))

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
		node.clear()
		for k, v in sorted_items:
			if recursive:
				_sort_object_keys_in_place(v, descending=descending, recursive=True)
			node[k] = v
	elif isinstance(node, list) and recursive:
		for item in node:
			_sort_object_keys_in_place(item, descending=descending, recursive=True)


def _collect_object_keys(items, max_depth=3):
	"""Collect unique dot-notated keys and sample values across array objects."""
	key_samples = {}
	key_order = []

	def _walk(obj, prefix, depth):
		if not isinstance(obj, dict) or depth > max_depth:
			return
		for k, v in obj.items():
			full_key = "{}.{}".format(prefix, k) if prefix else k
			if full_key not in key_samples:
				key_order.append(full_key)
				key_samples[full_key] = v
			elif key_samples[full_key] is None and v is not None:
				key_samples[full_key] = v

			if isinstance(v, dict):
				_walk(v, full_key, depth + 1)

	for entry in items:
		_walk(entry, "", 1)

	return [(k, key_samples[k]) for k in key_order]


def _format_sample_annotation(sample_val):
	"""Build a concise type and sample preview string for ListInputItem."""
	if sample_val is None:
		return "null"
	if isinstance(sample_val, bool):
		return "bool (e.g., {})".format("true" if sample_val else "false")
	if isinstance(sample_val, (int, float)):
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
	"""Safely extract dot-notated property values with type-consistent fallback."""
	if not isinstance(item, dict):
		return (1, "")

	current = item
	for part in key_path.split("."):
		if isinstance(current, dict) and part in current:
			current = current[part]
		else:
			return (1, "")

	if current is None:
		return (1, "")
	if isinstance(current, bool):
		return (0, int(current))
	if isinstance(current, (int, float)):
		return (0, float(current))
	return (0, str(current).lower())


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
		return "Target array path (leave empty for root array, e.g., data.items)"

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
		return "Target path (leave empty for entire JSON document, e.g., config.settings)"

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
			target_list.sort(
				key=lambda item: _extract_sort_value(item, clean_key),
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
