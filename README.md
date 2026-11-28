# SortJson

A zero-dependency **Sublime Text 4** plugin to sort JSON and JSONC arrays of objects by property value or alphabetically sort JSON object property key names.

## Features
- **Sort JSON Arrays by Property (`sort_json`):**
  - Auto-detects the innermost enclosing JSON array under your primary cursor.
  - Populates an interactive Command Palette dropdown with discovered keys (up to 3 levels deep) along with inferred types and sample values.
  - Handles missing/null values gracefully and preserves numeric/boolean/string comparison order.
- **Sort JSON Object Property Keys (`sort_json_object_keys`):**
  - Auto-detects the enclosing object or array path under your cursor (or defaults to the root document).
  - Supports **Recursive** sorting (sorts every object across nested objects and arrays) or **Top-Level Only** sorting in ascending (`A -> Z`) or descending (`Z -> A`) order.
- **JSONC conversion:** The regular commands ask before removing comments or trailing commas and converting the affected region to plain JSON. With no selection, that region is the entire file, even when sorting only a nested object or array. With a selection, only the selected text is rewritten. Cancel leaves the buffer unchanged.
- **Plain JSON only:** Use the **(Plain JSON Only)** variants in the Command Palette, or pass `"json_only": true` in command arguments. They reject comments and trailing commas in the region being sorted instead of converting it. Both modes reject `NaN` and infinities and reformat the region on a successful sort.
- **Editor Indentation Preservation:** Formats output using your active view's `translate_tabs_to_spaces` and `tab_size` settings.

## Installation

### Via Package Control
1. Open the Command Palette (`Ctrl+Shift+P` / `Cmd+Shift+P`).
2. Run **Package Control: Install Package** and search for `SortJson`.

### Manual Installation
1. In Sublime Text 4, open **Preferences > Browse Packages...**.
2. Clone or copy this repository into `Packages/SortJson`:
   ```bash
   git clone https://github.com/derek3e01/Sublime-Text-SortJson.git SortJson
   ```

## Usage
SortJson supports one selection or cursor at a time. It rejects multiple selections or cursors without changing the buffer.

- **Sort Array by Property:**
  - Command Palette: **JSON: Sort Array by Property**
  - Menu: **Edit > Sort JSON > Sort Array by Property...**
- **Sort Object Property Keys:**
  - Command Palette: **JSON: Sort Object Property Keys**
  - Menu: **Edit > Sort JSON > Sort Object Property Keys...**

## Tip: Custom Keyboard Shortcuts
To avoid conflicting with your existing shortcuts, this package does not define default key bindings. You can add your own via **Preferences > Key Bindings**:

### Windows / Linux (`Default (Windows).sublime-keymap` / `Default (Linux).sublime-keymap`)
```json
[
	{
		"keys": ["ctrl+alt+s"],
		"command": "show_overlay",
		"args": {
			"overlay": "command_palette",
			"command": "sort_json"
		},
		"context": [
			{
				"key": "selector",
				"operator": "equal",
				"operand": "source.json, source.json.sublime"
			}
		]
	},
	{
		"keys": ["ctrl+alt+k"],
		"command": "show_overlay",
		"args": {
			"overlay": "command_palette",
			"command": "sort_json_object_keys"
		},
		"context": [
			{
				"key": "selector",
				"operator": "equal",
				"operand": "source.json, source.json.sublime"
			}
		]
	}
]
```

### macOS (`Default (OSX).sublime-keymap`)
```json
[
	{
		"keys": ["super+alt+s"],
		"command": "show_overlay",
		"args": {
			"overlay": "command_palette",
			"command": "sort_json"
		},
		"context": [
			{
				"key": "selector",
				"operator": "equal",
				"operand": "source.json, source.json.sublime"
			}
		]
	},
	{
		"keys": ["super+alt+k"],
		"command": "show_overlay",
		"args": {
			"overlay": "command_palette",
			"command": "sort_json_object_keys"
		},
		"context": [
			{
				"key": "selector",
				"operator": "equal",
				"operand": "source.json, source.json.sublime"
			}
		]
	}
]
```

## Tip: Optional Context Menu Entries
To keep your right-click menu uncluttered, this package does not add context menu items by default. If you prefer accessing these commands from the editor context menu, create `Packages/User/Context.sublime-menu` with the following contents:

```json
[
	{
		"caption": "Sort JSON",
		"id": "sort-json-context",
		"children": [
			{
				"caption": "Sort Array by Property...",
				"command": "show_overlay",
				"args": {
					"overlay": "command_palette",
					"command": "sort_json"
				}
			},
			{
				"caption": "Sort Object Property Keys...",
				"command": "show_overlay",
				"args": {
					"overlay": "command_palette",
					"command": "sort_json_object_keys"
				}
			}
		]
	}
]
```

## License
MIT License — see [LICENSE](LICENSE).
