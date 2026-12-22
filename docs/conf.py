# Configuration file for the Sphinx documentation builder.
#
# This file only contains a selection of the most common options. For a full
# list see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

# -- Path setup --------------------------------------------------------------

import os
import sys

# The version below comes from the package in the repository root.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from phone_verify import __version__  # noqa: E402

# -- Project information -----------------------------------------------------

project = "Django Phone Verify"
copyright = "2017-2026, Sanyam Khurana"
author = "Sanyam Khurana"

# The full version, including alpha/beta/rc tags
release = __version__

# The short X.Y version
version = ".".join(release.split(".")[:2])

master_doc = "index"

# -- General configuration ---------------------------------------------------

# Add any paths that contain templates here, relative to this directory.
# templates_path = ["_templates"]

# List of patterns, relative to source directory, that match files and
# directories to ignore when looking for source files.
# This pattern also affects html_static_path and html_extra_path.
exclude_patterns = ["_build", ".DS_Store"]


# -- Options for HTML output -------------------------------------------------

# The theme to use for HTML and HTML Help pages.  See the documentation for
# a list of builtin themes.
#
html_theme = "sphinx_book_theme"

# Add any paths that contain custom static files (such as style sheets) here,
# relative to this directory. They are copied after the builtin static files,
# so a file named "default.css" will overwrite the builtin "default.css".
# html_static_path = ["_static"]
