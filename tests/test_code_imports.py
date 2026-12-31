"""Reading library names, and nothing else, from import lines."""

import pytest

from repoclue.code_imports import MAX_CODE_BYTES, imported_names, libraries_in_code, may_open


@pytest.mark.parametrize(
    "name",
    ["secrets.py", "my_api_key.py", "config.js", "settings.py", "auth-token.ts", "x.config.js"]
    + [".env", "notes.txt", "key.pem", "data.json"],
)
def test_private_or_other_files_are_not_opened(name):
    assert not may_open(name)


@pytest.mark.parametrize("name", ["main.py", "keyboard.py", "tokenizer.py", "App.tsx", "a.ipynb"])
def test_ordinary_code_may_be_opened(name):
    assert may_open(name)


@pytest.mark.parametrize(
    ("line", "names"),
    [
        ("import pygame", {"pygame"}),
        ("import os, numpy as np, torch.nn", {"numpy", "torch"}),
        ("from sklearn.svm import SVC", {"scikit-learn"}),
        ("    import bs4  # only here", {"beautifulsoup4"}),
        ('    "import pandas as pd\\n",', {"pandas"}),
        ("from .local import thing", set()),
        ("key = 'import pygame'", set()),
        ("# import pygame", set()),
        ("important = 1", set()),
    ],
)
def test_python_lines(line, names):
    assert imported_names([line], ".py") == names


@pytest.mark.parametrize(
    ("line", "names"),
    [
        ("import React, { useState } from 'react'", {"react"}),
        ('import "leaflet/dist/leaflet.css"', {"leaflet"}),
        ("} from '@scope/pkg/deep'", {"@scope/pkg"}),
        ('const a = require("express")', {"express"}),
        ("import x from './local'", set()),
        ("import x from '@/components/x'", set()),
        ("import fs from 'fs'", set()),
        ("import path from 'node:path'", set()),
        ("const password = 'react'", set()),
    ],
)
def test_javascript_lines(line, names):
    assert imported_names([line], ".js") == names


def test_only_the_start_of_a_long_file_is_read(tmp_path):
    path = tmp_path / "a.py"
    path.write_text("import numpy\n" + "x = 1\n" * MAX_CODE_BYTES + "import torch\n", "utf-8")
    assert libraries_in_code([path, tmp_path / "missing.py"], set()) == {"numpy"}
