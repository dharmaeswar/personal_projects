from ops.service_platform_onboarding import ServiceSpec, onboard, validate


def good(**kw):
    base = dict(name="checkout-api", team="commerce",
                namespace="commerce-checkout-api",
                image="registry.example/checkout-api:1.4.2",
                triggers=["http", "sqs"],
                rbac={"commerce-devs": "deployer"},
                ingress_host="checkout.internal.example.com",
                gitops_path="apps/commerce/checkout-api.yaml",
                regions=["us-west-2", "us-east-1"],
                secret_refs=["vault://commerce/checkout/db"],
                oncall="commerce-oncall")
    base.update(kw)
    return ServiceSpec(**base)


def test_good_spec_is_ready():
    r = validate(good())
    assert r["ok"] and r["errors"] == [] and r["score"] == 100


def test_cluster_admin_rbac_blocked():
    r = validate(good(rbac={"everyone": "cluster-admin"}))
    assert not r["ok"] and any("cluster-wide" in e for e in r["errors"])


def test_namespace_must_be_team_owned():
    assert not validate(good(namespace="kube-system"))["ok"]


def test_latest_image_blocked():
    assert not validate(good(image="registry.example/x:latest"))["ok"]


def test_unknown_trigger_blocked():
    assert not validate(good(triggers=["http", "ftp"]))["ok"]


def test_scheduled_job_needs_no_ingress():
    r = validate(good(triggers=["schedule"], ingress_host=""))
    assert r["ok"]


def test_expiring_cert_blocked_and_warned():
    assert not validate(good(cert_days_to_expiry=3))["ok"]
    r = validate(good(cert_days_to_expiry=20))
    assert r["ok"] and any("certificate" in w for w in r["warnings"])


def test_gitops_manifest_required():
    assert not validate(good(gitops_path=""))["ok"]


def test_observability_signals_required():
    for kw in ({"metrics": False}, {"traces": False}, {"logs": False}):
        assert not validate(good(**kw))["ok"]


def test_plaintext_secret_blocked():
    assert not validate(good(secret_refs=["hunter2"]))["ok"]


def test_oncall_required_and_single_region_warns():
    assert not validate(good(oncall=""))["ok"]
    r = validate(good(regions=["us-west-2"]))
    assert r["ok"] and any("single-region" in w for w in r["warnings"])


def test_batch_onboard_summary():
    report = onboard([good(), good(name="bad-svc", namespace="other-bad-svc",
                                   image="x:latest")])
    assert report["ready"] == ["checkout-api"]
    assert report["blocked"] == ["bad-svc"]
    assert report["ready_ratio"] == 0.5
