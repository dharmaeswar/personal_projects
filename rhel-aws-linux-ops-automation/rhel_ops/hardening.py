"""OS hardening checks for a RHEL 8 server config.

Each check is a small predicate over a plain config dict (SSH settings,
SELinux mode, firewall state, running services, kernel parameters). A check
yields a Finding with pass/fail and a severity; nothing here touches a real
server.
"""

from dataclasses import dataclass

REQUIRED_KERNEL_PARAMS = {
    "net.ipv4.ip_forward": "0",
    "net.ipv4.conf.all.accept_redirects": "0",
    "net.ipv4.conf.all.send_redirects": "0",
    "kernel.randomize_va_space": "2",
}
UNNEEDED_SERVICES = {"telnet", "rsh", "vsftpd", "xinetd", "cups"}


@dataclass
class Finding:
    check: str
    passed: bool
    severity: str  # high | medium | low
    detail: str


def check_ssh(config):
    ssh = config.get("ssh", {})
    findings = []
    findings.append(Finding(
        "ssh-root-login-disabled",
        ssh.get("permit_root_login") in ("no", "prohibit-password"),
        "high",
        f"PermitRootLogin={ssh.get('permit_root_login')}",
    ))
    findings.append(Finding(
        "ssh-password-auth-disabled",
        ssh.get("password_authentication") == "no",
        "high",
        f"PasswordAuthentication={ssh.get('password_authentication')}",
    ))
    findings.append(Finding(
        "ssh-protocol-2",
        ssh.get("protocol") in (2, "2"),
        "medium",
        f"Protocol={ssh.get('protocol')}",
    ))
    return findings


def check_selinux(config):
    mode = config.get("selinux", "")
    return [Finding(
        "selinux-enforcing", mode == "enforcing", "high",
        f"SELinux mode={mode or 'unset'}",
    )]


def check_firewall(config):
    running = config.get("firewalld_running", False)
    return [Finding(
        "firewalld-running", bool(running), "high",
        "firewalld running" if running else "firewalld not running",
    )]


def check_services(config):
    running = set(config.get("running_services", []))
    bad = sorted(running & UNNEEDED_SERVICES)
    return [Finding(
        "no-unneeded-services", not bad, "medium",
        f"unneeded services running: {', '.join(bad)}" if bad
        else "no unneeded services running",
    )]


def check_kernel_params(config):
    params = config.get("kernel_params", {})
    findings = []
    for name, want in REQUIRED_KERNEL_PARAMS.items():
        got = params.get(name)
        findings.append(Finding(
            f"kernel-{name}", str(got) == want, "medium",
            f"{name}={got} (want {want})",
        ))
    return findings


ALL_CHECKS = (
    check_ssh, check_selinux, check_firewall, check_services,
    check_kernel_params,
)


def run_hardening_checks(config):
    """Run every hardening check; returns (findings, passed, failed)."""
    findings = []
    for check in ALL_CHECKS:
        findings.extend(check(config))
    passed = [f for f in findings if f.passed]
    failed = [f for f in findings if not f.passed]
    return findings, passed, failed


def hardening_score(config):
    findings, passed, _ = run_hardening_checks(config)
    if not findings:
        return 0.0
    return round(100.0 * len(passed) / len(findings), 1)
