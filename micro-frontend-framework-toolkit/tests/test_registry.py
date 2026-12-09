from mfe.registry import MicroFrontendRegistry, RemoteApp


def _billing():
    return RemoteApp(
        name="billing",
        version="1.4.0",
        exposes={"InvoiceTable": "1.4.0"},
        shared={"react": "18.2.0"},
        entry_url="https://cdn.example.com/billing/remoteEntry.js",
    )


def test_register_valid_remote():
    registry = MicroFrontendRegistry()
    assert registry.register(_billing()) == []
    assert len(registry.remotes()) == 1


def test_duplicate_remote_rejected():
    registry = MicroFrontendRegistry()
    registry.register(_billing())
    errors = registry.register(_billing())
    assert errors == ["remote 'billing' is already registered"]


def test_bad_name_and_version_rejected():
    registry = MicroFrontendRegistry()
    errors = registry.register(RemoteApp(name="Billing_App", version="1.4"))
    assert any("kebab-case" in e for e in errors)
    assert any("semver" in e for e in errors)


def test_bad_entry_url_rejected():
    registry = MicroFrontendRegistry()
    errors = registry.register(
        RemoteApp(name="billing", version="1.0.0", entry_url="ftp://x/y.js")
    )
    assert any("http(s)" in e for e in errors)


def test_resolve_component():
    registry = MicroFrontendRegistry()
    registry.register(_billing())
    assert registry.resolve_component("InvoiceTable").name == "billing"
    assert registry.resolve_component("Missing") is None


def test_shared_conflict_flagged():
    registry = MicroFrontendRegistry()
    registry.register(_billing())
    registry.register(
        RemoteApp(name="dashboard", version="2.0.0", shared={"react": "17.0.2"})
    )
    conflicts = registry.shared_conflicts()
    assert len(conflicts) == 1
    assert "react" in conflicts[0] and "v18" in conflicts[0] and "v17" in conflicts[0]


def test_no_conflict_same_major():
    registry = MicroFrontendRegistry()
    registry.register(_billing())
    registry.register(
        RemoteApp(name="dashboard", version="2.0.0", shared={"react": "18.3.1"})
    )
    assert registry.shared_conflicts() == []


def test_unregister():
    registry = MicroFrontendRegistry()
    registry.register(_billing())
    assert registry.unregister("billing") is True
    assert registry.unregister("billing") is False


def test_tenant_report():
    registry = MicroFrontendRegistry()
    registry.register(_billing())
    report = registry.tenant_report()
    assert report["remotes"] == 1
    assert report["components"] == ["InvoiceTable"]
    assert report["conflicts"] == []
