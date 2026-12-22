<div align="center">

# KEYFIX

**Fix text typed in the wrong keyboard layout.**

A lightweight Windows utility built with Python and Tkinter.

[Features](#features) · [Installation](#installation) · [Usage](#usage)

</div>

---

## Overview

KEYFIX helps convert text that was accidentally typed using the wrong keyboard layout.
It provides a desktop interface, configurable global hotkeys, and options for working
with selected text or a line of text.

## Features

- Convert text between English and Russian keyboard layouts.
- Configure a global hotkey.
- Choose how much text to process.
- Interactive keyboard-oriented interface.
- Save settings in the Windows Registry.
- Optional launch on Windows startup.
- Prevent multiple instances from running at the same time.

## Requirements

- Windows
- Python 3.10 or newer
- `keyboard`
- `pyperclip`

## Installation

1. Clone or download this repository.
2. Open a terminal in the project folder.
3. Install dependencies:

```bash
python -m pip install -r requirements.txt
```

4. Run KEYFIX:

```bash
python main.py
```

Some global keyboard-hook features may require running the terminal or application
with appropriate Windows permissions.

## Project structure

```text
KEYFIX/
├── main.py
├── requirements.txt
├── README.md
└── .gitignore
```

## Notes

KEYFIX is designed for Windows. It uses Windows-specific APIs and Registry settings,
so it is not intended to run unchanged on macOS or Linux.

## License

No license has been specified yet. All rights remain with the author unless a license
is added to this repository.
