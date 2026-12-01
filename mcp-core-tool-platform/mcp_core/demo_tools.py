"""Demo tools: synthetic tools over seeded in-memory data.

These exist to exercise the protocol end to end. Nothing here touches a
real repository, a real issue tracker, or a real filesystem: repos, issues,
and files are seeded dicts.
"""

import json

SEEDED_REPOS = [
    {"owner": "acme", "name": "billing-service", "language": "Python",
     "stars": 128, "description": "Usage-based billing for the Acme platform."},
    {"owner": "acme", "name": "billing-worker", "language": "Go",
     "stars": 41, "description": "Async worker that settles billing events."},
    {"owner": "acme", "name": "docs-site", "language": "JavaScript",
     "stars": 87, "description": "Public documentation site for Acme."},
]

SEEDED_FILES = {
    "acme/billing-service/README.md": "# billing-service\n\nUsage-based billing for the Acme platform.\n",
    "acme/billing-service/src/billing.py": "def charge(customer_id, amount_cents):\n    return {'customer': customer_id, 'charged': amount_cents}\n",
}

ISSUES = []


def repo_search(arguments):
    query = arguments["query"].lower()
    limit = arguments.get("limit", 5)
    matches = [r for r in SEEDED_REPOS
               if query in r["name"].lower() or query in r["description"].lower()]
    return json.dumps(matches[:limit], indent=2)


def issue_create(arguments):
    issue = {
        "id": len(ISSUES) + 1,
        "repo": "%s/%s" % (arguments["owner"], arguments["repo"]),
        "title": arguments["title"],
        "labels": arguments.get("labels", []),
        "state": "open",
    }
    ISSUES.append(issue)
    return json.dumps(issue, indent=2)


def file_read(arguments):
    path = "%s/%s/%s" % (arguments["owner"], arguments["repo"], arguments["path"])
    content = SEEDED_FILES.get(path)
    if content is None:
        return "File not found: %s" % path
    return content


def repo_search_spec():
    return {
        "name": "repo_search",
        "description": "Search the seeded repository index by name or description.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "minLength": 1},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        "scopes": ["repos:read"],
    }


def issue_create_spec():
    return {
        "name": "issue_create",
        "description": "Open an issue in a seeded repository.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "owner": {"type": "string", "minLength": 1},
                "repo": {"type": "string", "minLength": 1},
                "title": {"type": "string", "minLength": 1, "maxLength": 200},
                "labels": {"type": "array", "items": {"type": "string"}, "maxItems": 10},
            },
            "required": ["owner", "repo", "title"],
            "additionalProperties": False,
        },
        "scopes": ["issues:write"],
    }


def file_read_spec():
    return {
        "name": "file_read",
        "description": "Read a seeded file from a repository.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "owner": {"type": "string", "minLength": 1},
                "repo": {"type": "string", "minLength": 1},
                "path": {"type": "string", "minLength": 1},
            },
            "required": ["owner", "repo", "path"],
            "additionalProperties": False,
        },
        "scopes": ["repos:read"],
    }
