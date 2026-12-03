from utils.patch import apply_search_replace_patch


def test_search_replace_still_applies():
    new_content, error = apply_search_replace_patch(
        "hello\n",
        "<<<<<<< SEARCH\nhello\n=======\nworld\n>>>>>>> REPLACE",
    )
    assert error is None
    assert new_content == "world\n"


def test_begin_patch_replaces_import_block():
    original = (
        "import sys\n"
        "import pytest\n"
        "from unittest.mock import MagicMock\n"
        "\n"
        "from scraper_service.scraper import run_scraper\n"
    )
    patch = """*** Begin Patch
*** Update File: tests/scraper_service/test_scraper.py
@@
-import sys
-import pytest
-from unittest.mock import MagicMock
-
-from scraper_service.scraper import run_scraper
+import sys
+import types
+import pytest
+from unittest.mock import MagicMock
*** End Patch"""
    new_content, error = apply_search_replace_patch(original, patch)
    assert error is None
    assert new_content == (
        "import sys\n"
        "import types\n"
        "import pytest\n"
        "from unittest.mock import MagicMock\n"
    )


def test_begin_patch_keeps_context_lines():
    original = "def test_ok():\n    assert True\n    assert False\n"
    patch = """*** Begin Patch
@@
 def test_ok():
-    assert True
+    assert 1 == 1
     assert False
*** End Patch"""
    new_content, error = apply_search_replace_patch(original, patch)
    assert error is None
    assert new_content == "def test_ok():\n    assert 1 == 1\n    assert False\n"
