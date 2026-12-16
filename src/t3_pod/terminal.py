"""Human-facing launcher messages."""

import os
import sys
from typing import TextIO


def display(value: object) -> str:
    """Escape terminal controls without changing the stored value."""
    text = str(value)
    return text if text.isprintable() else repr(text)


def style(text: str, stream: TextIO, code: str = "1;36") -> str:
    if stream.isatty() and "NO_COLOR" not in os.environ:
        return f"\033[{code}m{text}\033[0m"
    return text


def heading(text: str) -> None:
    """Start a decision block before its supporting details."""
    print("\n\n" + style(f"t3-pod: {text}", sys.stdout))


def format_profile(name: str, source: str, *, automatic: bool = False) -> str:
    grant = style(name, sys.stdout, "32" if automatic else "33")
    return f"{grant} " + style(f"({source})", sys.stdout, "2")


def question(text: str, *, secret: bool = False, grouped: bool = False) -> str:
    stream = sys.stderr if secret else sys.stdout
    if grouped:
        return style(text, stream)
    return "\n\n" + style(f"t3-pod: {text}", stream)


def ask(text: str, *, grouped: bool = False) -> str:
    print(question(text, grouped=grouped), end="", flush=True)
    return input()


def report_ready(hint: str, where: str = "") -> None:
    print(style(f"T3 is ready{where}.", sys.stdout), hint, flush=True)


def report_error(message: str) -> None:
    sys.stdout.flush()
    print(f"\n\n{style('t3-pod: error:', sys.stderr)} {message}", file=sys.stderr)
