"""Top level API.

.. data:: __version__
    :type: str

    Version number as calculated by https://github.com/pypa/setuptools_scm
"""

try:
    from ._version import __version__
except ImportError:
    __version__ = "0+checkout"

__all__ = ["__version__"]
