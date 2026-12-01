"""Resource registry: versioned content behind URI templates.

`resources/list` exposes what exists; `resources/read` serves the content
for a URI like repo://{owner}/{repo}/README. A missing URI is a typed
error, not an empty answer.
"""

import re

from .jsonrpc import INVALID_PARAMS, JsonRpcError


class Resource:
    def __init__(self, uri_template, name, description, mime_type, reader):
        self.uri_template = uri_template
        self.name = name
        self.description = description
        self.mime_type = mime_type
        self.reader = reader
        pattern = re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", uri_template)
        self._regex = re.compile("^" + pattern + "$")

    def match(self, uri):
        match = self._regex.match(uri)
        return match.groupdict() if match else None

    def to_dict(self, example_uri=None):
        data = {
            "uri": example_uri or self.uri_template,
            "name": self.name,
            "description": self.description,
            "mimeType": self.mime_type,
        }
        return data


class ResourceRegistry:
    def __init__(self):
        self._resources = []

    def register(self, resource):
        self._resources.append(resource)

    def list_resources(self):
        return [r.to_dict() for r in self._resources]

    def read(self, uri):
        if not isinstance(uri, str) or not uri:
            raise JsonRpcError(INVALID_PARAMS, "resources/read requires a uri string")
        for resource in self._resources:
            params = resource.match(uri)
            if params is not None:
                content = resource.reader(params)
                if content is None:
                    raise JsonRpcError(INVALID_PARAMS, "Resource not found: %s" % uri)
                return {"contents": [{"uri": uri, "mimeType": resource.mime_type,
                                      "text": content}]}
        raise JsonRpcError(INVALID_PARAMS, "No resource matches uri: %s" % uri)
