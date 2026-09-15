"""Live smoke tests against stampchain.io — skipped when the API is unreachable."""
import asyncio
import json
import socket

import pytest

from stampchain_mcp.server import mcp, TOOL_COUNT


def _online() -> bool:
    try:
        socket.create_connection(("stampchain.io", 443), timeout=5).close()
        return True
    except OSError:
        return False


pytestmark = pytest.mark.skipif(not _online(), reason="stampchain.io unreachable")


def _call(name, **args):
    r = asyncio.run(mcp.call_tool(name, args))
    return json.loads(r.content[0].text)


def test_tool_count():
    tools = asyncio.run(mcp.list_tools())
    assert len(tools) == TOOL_COUNT
    for t in tools:
        assert t.description and len(t.description) > 40, t.name


def test_no_write_tools():
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    for forbidden in ("mint", "send", "psbt", "create", "attach", "detach", "dispense_", "sign", "broadcast"):
        assert not any(forbidden in n for n in names), forbidden


def test_health():
    d = _call("stampchain_health")
    assert d.get("status") == "OK"
    assert d["services"]["blockSync"]["indexed"] > 700_000


def test_stamp_one_strips_image():
    d = _call("get_stamp", stamp_id="1")
    stamp = d["data"]["stamp"]
    assert stamp["stamp"] == 1
    assert "stamp_base64" not in stamp
    assert "stamp_base64" in _call("get_stamp", stamp_id="1", include_image_base64=True)["data"]["stamp"]


def test_src20_bundle():
    d = _call("get_src20", tick="KEVIN")
    assert d["mint"]["mintStatus"]["tick"] == "kevin"
    assert "price_btc" in d["market"]
    assert "volume_7d" in d["note"]


def test_market_ranking():
    d = _call("src20_market", limit=3)
    assert len(d["data"]) == 3
    assert "dataQualityScore" in d["data"][0]


def test_error_shape():
    d = _call("get_stamp", stamp_id="not-a-stamp-xyz")
    assert d.get("error") and d.get("http_status") in (400, 404)
