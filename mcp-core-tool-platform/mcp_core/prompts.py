"""Prompt registry: reusable prompt templates with validated arguments.

`prompts/list` exposes the templates; `prompts/get` renders one with
caller-supplied arguments, validating required arguments first.
"""

from .jsonrpc import INVALID_PARAMS, JsonRpcError


class Prompt:
    def __init__(self, name, description, template, arguments=()):
        self.name = name
        self.description = description
        self.template = template
        self.arguments = tuple(arguments)  # (name, required, description)

    def to_dict(self):
        return {
            "name": self.name,
            "description": self.description,
            "arguments": [
                {"name": n, "required": r, "description": d}
                for n, r, d in self.arguments
            ],
        }

    def render(self, arguments):
        arguments = arguments or {}
        missing = [n for n, required, _ in self.arguments
                   if required and n not in arguments]
        if missing:
            raise JsonRpcError(
                INVALID_PARAMS,
                "prompts/get %s missing required arguments: %s" % (self.name, ", ".join(missing)),
            )
        text = self.template
        for key, value in arguments.items():
            text = text.replace("{{%s}}" % key, str(value))
        return {"description": self.description,
                "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}


class PromptRegistry:
    def __init__(self):
        self._prompts = {}

    def register(self, prompt):
        if prompt.name in self._prompts:
            raise ValueError("prompt already registered: %s" % prompt.name)
        self._prompts[prompt.name] = prompt

    def list_prompts(self):
        return [p.to_dict() for p in self._prompts.values()]

    def get(self, name, arguments=None):
        prompt = self._prompts.get(name)
        if prompt is None:
            raise JsonRpcError(INVALID_PARAMS, "Unknown prompt: %s" % name)
        return prompt.render(arguments)
