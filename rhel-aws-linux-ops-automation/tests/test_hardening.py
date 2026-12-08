from rhel_ops.hardening import (
    run_hardening_checks, hardening_score, check_ssh, check_kernel_params,
)


def good_config():
    return {
        "ssh": {"permit_root_login": "no", "password_authentication": "no",
                "protocol": 2},
        "selinux": "enforcing",
        "firewalld_running": True,
        "running_services": ["sshd", "chronyd"],
        "kernel_params": {
            "net.ipv4.ip_forward": "0",
            "net.ipv4.conf.all.accept_redirects": "0",
            "net.ipv4.conf.all.send_redirects": "0",
            "kernel.randomize_va_space": "2",
        },
    }


def test_good_config_passes_everything():
    _, passed, failed = run_hardening_checks(good_config())
    assert failed == []
    assert len(passed) == 10
    assert hardening_score(good_config()) == 100.0


def test_root_login_fails_high_severity():
    config = good_config()
    config["ssh"]["permit_root_login"] = "yes"
    findings, _, failed = run_hardening_checks(config)
    bad = [f for f in failed if f.check == "ssh-root-login-disabled"]
    assert len(bad) == 1 and bad[0].severity == "high"


def test_password_auth_fails():
    config = good_config()
    config["ssh"]["password_authentication"] = "yes"
    _, _, failed = run_hardening_checks(config)
    assert any(f.check == "ssh-password-auth-disabled" for f in failed)


def test_selinux_permissive_fails():
    config = good_config()
    config["selinux"] = "permissive"
    _, _, failed = run_hardening_checks(config)
    assert any(f.check == "selinux-enforcing" for f in failed)


def test_firewall_down_fails():
    config = good_config()
    config["firewalld_running"] = False
    _, _, failed = run_hardening_checks(config)
    assert any(f.check == "firewalld-running" for f in failed)


def test_unneeded_service_flagged():
    config = good_config()
    config["running_services"] = ["sshd", "telnet", "cups"]
    _, _, failed = run_hardening_checks(config)
    bad = [f for f in failed if f.check == "no-unneeded-services"]
    assert len(bad) == 1
    assert "telnet" in bad[0].detail and "cups" in bad[0].detail


def test_wrong_kernel_param_flagged():
    config = good_config()
    config["kernel_params"]["net.ipv4.ip_forward"] = "1"
    bad = [f for f in check_kernel_params(config) if not f.passed]
    assert len(bad) == 1
    assert bad[0].check == "kernel-net.ipv4.ip_forward"


def test_score_reflects_partial_pass():
    config = good_config()
    config["ssh"]["permit_root_login"] = "yes"
    score = hardening_score(config)
    assert score == 90.0  # 9 of 10 checks pass


def test_empty_config_fails_most_checks():
    _, passed, failed = run_hardening_checks({})
    assert len(failed) >= 8
    assert hardening_score({}) < 50.0
