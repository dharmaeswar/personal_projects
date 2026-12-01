import json

import pytest

from mcp_core.jsonrpc import (INTERNAL_ERROR, INVALID_PARAMS,
                             INVALID_REQUEST, METHOD_NOT_FOUND, PARSE_ERROR,
                             JsonRpcError, encode_notification, error_response,
                             parse_message)


def test_parse_request():
    req = parse_message('{"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {}}')
    assert req.method == "ping" and req.request_id == 1 and not req.is_notification


def test_parse_notification_has_no_id():
    req = parse_message('{"jsonrpc": "2.0", "method": "notifications/initialized"}')
    assert req.is_notification


def test_parse_bad_json_is_parse_error():
    with pytest.raises(JsonRpcError) as exc:
        parse_message('{"jsonrpc": "2.0", "method": ')
    assert exc.value.code == PARSE_ERROR


def test_parse_missing_version_is_invalid_request():
    with pytest.raises(JsonRpcError) as exc:
        parse_message('{"id": 1, "method": "ping"}')
    assert exc.value.code == INVALID_REQUEST


def test_parse_non_object_is_invalid_request():
    with pytest.raises(JsonRpcError) as exc:
        parse_message('"hello"')
    assert exc.value.code == INVALID_REQUEST


def test_parse_empty_batch_is_invalid_request():
    with pytest.raises(JsonRpcError) as exc:
        parse_message('[]')
    assert exc.value.code == INVALID_REQUEST


def test_parse_batch_returns_list():
    msgs = parse_message('[{"jsonrpc": "2.0", "id": 1, "method": "ping"},'
                         '{"jsonrpc": "2.0", "method": "notifications/initialized"}]')
    assert len(msgs) == 2 and msgs[0].request_id == 1 and msgs[1].is_notification


def test_error_response_shape():
    resp = error_response(7, METHOD_NOT_FOUND, "Method not found: foo")
    d = resp.to_dict()
    assert d["id"] == 7 and d["error"]["code"] == METHOD_NOT_FOUND
    assert json.loads(resp.to_json())["error"]["message"].startswith("Method not found")


def test_encode_notification_has_no_id():
    payload = json.loads(encode_notification("tools/list_changed"))
    assert payload["method"] == "tools/list_changed" and "id" not in payload
