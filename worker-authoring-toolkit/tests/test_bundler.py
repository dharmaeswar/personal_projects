"""Tests for the module bundler."""

from workbench.bundler import bundle


def test_single_module_bundle():
    result, errors = bundle("src/index.js", {"src/index.js": "export default {};"})
    assert errors == []
    assert result.modules == ["src/index.js"]
    assert result.size_bytes == len("export default {};".encode())


def test_dependency_comes_first():
    modules = {
        "src/index.js": "import { h } from './helper.js';\nexport default h;",
        "src/helper.js": "export const h = 1;",
    }
    result, errors = bundle("src/index.js", modules)
    assert errors == []
    assert result.modules == ["src/helper.js", "src/index.js"]


def test_missing_dependency_is_error():
    modules = {"src/index.js": "import { h } from './missing.js';"}
    result, errors = bundle("src/index.js", modules)
    assert result is None
    assert any("missing.js" in e for e in errors)


def test_import_cycle_is_error():
    modules = {
        "src/a.js": "import './b.js';",
        "src/b.js": "import './a.js';",
    }
    result, errors = bundle("src/a.js", modules)
    assert result is None
    assert any("cycle" in e for e in errors)


def test_missing_entry_is_error():
    result, errors = bundle("src/index.js", {})
    assert result is None
    assert any("entry" in e for e in errors)


def test_size_budget_enforced():
    modules = {"src/index.js": "x" * 100}
    result, errors = bundle("src/index.js", modules, size_budget_bytes=50)
    assert result is None
    assert any("over the" in e for e in errors)


def test_require_style_imports_resolved():
    modules = {
        "src/index.js": "const u = require('./util.js');",
        "src/util.js": "module.exports = {};",
    }
    result, errors = bundle("src/index.js", modules)
    assert errors == []
    assert result.modules == ["src/util.js", "src/index.js"]
