"""Human-facing launcher messages."""

import os
import sys
from typing import TextIO


def display(value: object) -> str:
    """Escape terminal controls without changing the stored value."""
    text = str(value)
    return text if text.isprintable() else repr(text)


def label(text: str, stream: TextIO) -> str:
    if stream.isatty() and "NO_COLOR" not in os.environ:
        return f"\033[1;36m{text}\033[0m"
    return text


def question(text: str, *, secret: bool = False) -> str:
    stream = sys.stderr if secret else sys.stdout
    return f"\n\n{label('t3-pod:', stream)} {text}"


def ask(text: str) -> str:
    print(question(text), end="", flush=True)
    return input()


def report_error(message: str) -> None:
    sys.stdout.flush()
    print(f"\n\n{label('t3-pod: error:', sys.stderr)} {message}", file=sys.stderr)
