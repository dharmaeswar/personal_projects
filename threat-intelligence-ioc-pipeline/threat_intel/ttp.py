"""MITRE ATT&CK-style technique catalogue used for TTP mapping.

Only the technique IDs and names referenced by the synthetic feeds are
listed. These are public technique identifiers used as labels; the
mapping does not claim any real actor uses any of these techniques.
"""

TECHNIQUES = {
    "T1071.001": "Application Layer Protocol: Web Protocols",
    "T1027": "Obfuscated Files or Information",
    "T1566.002": "Phishing: Spearphishing Link",
    "T1566.001": "Phishing: Spearphishing Attachment",
    "T1204.002": "User Execution: Malicious File",
    "T1105": "Ingress Tool Transfer",
    "T1059.001": "Command and Scripting Interpreter: PowerShell",
    "T1595.002": "Active Scanning: Vulnerability Scanning",
    "T1573.002": "Encrypted Channel: Asymmetric Cryptography",
    "T1110.001": "Brute Force: Password Guessing",
}


def technique_name(technique_id):
    """Return the technique name, or None for an unknown ID."""
    return TECHNIQUES.get(technique_id)


def is_known(technique_id):
    return technique_id in TECHNIQUES
