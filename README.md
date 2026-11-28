# SortJsonArray

A zero-dependency **Sublime Text 4** plugin to sort JSON and JSONC arrays of objects by property value or alphabetically sort JSON object property key names.

## Features
- **Sort JSON Arrays by Property (`sort_json_array`):**
  - Auto-detects the innermost enclosing JSON array under your primary cursor.
  - Populates an interactive Command Palette dropdown with discovered keys (up to 3 levels deep) along with inferred types and sample values.
  - Handles missing/null values gracefully and preserves numeric/boolean/string comparison order.
- **Sort JSON Object Property Keys (`sort_json_object_keys`):**
  - Auto-detects the enclosing object or array path under your cursor (or defaults to the root document).
  - Supports **Recursive** sorting (sorts every object across nested objects and arrays) or **Top-Level Only** sorting in ascending (`A -> Z`) or descending (`Z -> A`) order.
- **JSONC Support:** Strips `//` line comments, `/* */` block comments, and trailing commas before parsing while preserving strings and exact line/column error offsets.
- **Editor Indentation Preservation:** Formats output using your active view's `translate_tabs_to_spaces` and `tab_size` settings.

## Installation

### Via Package Control (Once Published)
1. Open the Command Palette (`Ctrl+Shift+P` / `Cmd+Shift+P`).
2. Run **Package Control: Install Package** and search for `SortJsonArray`.

### Manual Installation
1. In Sublime Text 4, open **Preferences > Browse Packages...**.
2. Clone or copy this repository folder into `Packages/SortJsonArray`.

## Usage
- **Sort Array by Property:**
  - Command Palette: **JSON: Sort Array by Property**
  - Menu: **Edit > Sort JSON > Sort Array by Property...** (or right-click context menu)
- **Sort Object Property Keys:**
  - Command Palette: **JSON: Sort Object Property Keys**
  - Menu: **Edit > Sort JSON > Sort Object Property Keys...** (or right-click context menu)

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
      "command": "sort_json_array"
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
      "command": "sort_json_array"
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

## Publishing Checklist (Package Control)
1. Push this repository to GitHub (`https://github.com/derek3e01/SortJsonArray`) and update the `"details"` URL in `package-control-channel-entry.json` if needed.
2. Create an annotated semver Git tag (`git tag -a 1.0.0 -m "Release 1.0.0" && git push origin 1.0.0`).
3. Fork `wbond/package_control_channel`, add the entry from `package-control-channel-entry.json` into `repository/s.json` (sorted alphabetically by `"name"`), and open a Pull Request.
4. Remove `package-control-channel-entry.json` from the repo root if you prefer keeping channel metadata separate, or leave it for reference (Package Control ignores it).

## License
MIT License — see [LICENSE](LICENSE).
