#!/usr/bin/env python3
"""
stampchain-mcp — Bitcoin Stamps over the Model Context Protocol
================================================================
Read-only access to the stampchain.io explorer API for any MCP client
(Claude Desktop, Cursor, Windsurf, ElizaOS, LangGraph, ...).

What it covers: stamps (search, detail, holders, dispensers, sends,
dispenses, blocks), SRC-20 tokens (search, deploy + mint progress, market
data, balances, holder snapshots, transactions), SRC-101 (Bitcoin Name
Service deploys and wallet holdings), collections, and wallet balances.

What it will never do: sign, build or broadcast a transaction. The explorer
API has minting and PSBT endpoints; this server does not wrap them, so a
connected agent cannot spend or move anything. Buying from a dispenser is
a human step in the user's own wallet.

Install:
    pip install stampchain-mcp

Claude Desktop (~/.claude/claude_desktop_config.json):
    {"mcpServers": {"stampchain": {"command": "stampchain-mcp"}}}

Hosted (streamable HTTP): STAMPCHAIN_MCP_TRANSPORT=http stampchain-mcp
"""
import json
import logging
import os
import sys
from typing import Optional

from fastmcp import FastMCP

from stampchain_mcp import __version__
from stampchain_mcp.client import StampchainClient, strip_heavy

logging.basicConfig(stream=sys.stderr, level=logging.INFO,
                    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")
logger = logging.getLogger("stampchain-mcp")

TOOL_COUNT = 24

mcp = FastMCP(
    "Bitcoin Stamps (stampchain.io)",
    website_url="https://stampchain.io",
    instructions=(
        f"Bitcoin Stamps explorer — {TOOL_COUNT} read-only tools over the stampchain.io API. "
        "Stamps are data stored permanently in Bitcoin's UTXO set (bare multisig / OLGA P2WSH); "
        "SRC-20 is the fungible token standard on top, SRC-721 the NFT standard, SRC-101 the "
        "Bitcoin Name Service. Identify a stamp by its number, tx hash, or CPID (Counterparty "
        "asset id); identify an SRC-20 token by its tick. Addresses are Bitcoin addresses. "
        "Market fields come from third-party exchanges via the indexer: 24h volume is reliable, "
        "7d/30d/all-time volume are frequently 0 or null because the source exchanges do not "
        "publish them (see data_quality_score); floor prices come from open Counterparty "
        "dispensers. Prices are in BTC (and USD at the indexer's BTC price). "
        "This server cannot sign, build or send a transaction: buying, minting and transfers "
        "happen in the user's own wallet, never through an agent. "
        "Built by sailorpepe for the stampchain.io community; MIT."
    ),
    version=__version__,
)

client = StampchainClient()


def _j(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


def _page(limit: int, page: int) -> dict:
    return {"limit": max(1, min(int(limit), 500)), "page": max(1, int(page))}


# ─────────────────────────── system ───────────────────────────

@mcp.tool()
def stampchain_health() -> str:
    """Health of stampchain.io and its indexer: API/DB/mempool/XCP status,
    indexed vs network block height (isSynced), total stamps and SRC-20
    deployments, circuit-breaker state. Call first if other tools error."""
    return _j(client.get("/health"))


@mcp.tool()
def get_block(block: Optional[str] = None, last: int = 0) -> str:
    """A Bitcoin block as the Stamps indexer sees it. `block` = block index
    (height) or block hash; leave it empty and set `last` (1-50) to get the
    most recent N blocks instead. Returns block_time, hashes, tx_count."""
    if block:
        return _j(client.get(f"/block/{block}"))
    n = max(1, min(int(last) or 1, 50))
    return _j(client.get(f"/block/block_count/{n}"))


# ─────────────────────────── stamps ───────────────────────────

@mcp.tool()
def search_stamps(q: str) -> str:
    """Search stamps by free text (creator name, CPID / asset name such as
    NAMEDPEPE, stamp number, tx hash fragment). Returns stamp number, CPID,
    preview URL, mimetype, creator, tx hash. Negative stamp numbers are
    'cursed' stamps (pre-protocol-rule artifacts, still indexed)."""
    return _j(client.get("/stamps/search", {"q": q}))


@mcp.tool()
def list_stamps(page: int = 1, limit: int = 20, sort: str = "DESC",
                min_floor_price_btc: Optional[float] = None,
                max_floor_price_btc: Optional[float] = None,
                min_holder_count: Optional[int] = None,
                min_volume_24h: Optional[float] = None,
                min_data_quality_score: Optional[int] = None) -> str:
    """Paginated stamps, newest first by default (sort DESC/ASC by stamp
    number). Optional market filters apply to stamps that have market data
    (floor price in BTC from open dispensers, holder count, 24h volume,
    data_quality_score 0-10). Each row carries `ident` (STAMP, SRC-20,
    SRC-721) so a client can filter by protocol."""
    p = _page(limit, page)
    p.update({"sort": sort, "minFloorPriceBTC": min_floor_price_btc, "maxFloorPriceBTC": max_floor_price_btc,
              "minHolderCount": min_holder_count, "minVolume24h": min_volume_24h,
              "minDataQualityScore": min_data_quality_score})
    return _j(strip_heavy(client.get("/stamps", p)))


@mcp.tool()
def get_stamp(stamp_id: str, include_image_base64: bool = False) -> str:
    """One stamp by number, tx hash, or CPID: creator (+ creator_name if
    registered), supply, locked/divisible flags, mimetype, file hash and
    size, block and time, stamp_url (the rendered artwork), plus
    market_data and lowestPriceDispenser when the indexer has them. The
    base64 image payload is dropped unless include_image_base64=True."""
    d = client.get(f"/stamps/{stamp_id}")
    return _j(d if include_image_base64 else strip_heavy(d))


@mcp.tool()
def stamp_holders(stamp_id: str, limit: int = 50, page: int = 1) -> str:
    """Who holds a stamp: address, amount held, percentage of supply.
    Supply for most art stamps is 1; SRC-721 and editioned stamps spread
    across many holders."""
    return _j(client.get(f"/stamps/{stamp_id}/holders", _page(limit, page)))


@mcp.tool()
def stamp_dispensers(stamp_id: str, limit: int = 50, page: int = 1) -> str:
    """Counterparty dispensers for a stamp — the on-chain 'listings'. Each
    row: source/origin address, give_quantity, give_remaining,
    escrow_quantity, satoshirate and btcrate (price per unit), status
    (open/closed), tx hash. An open dispenser with give_remaining > 0 is a
    live offer; the lowest btcrate among them is the floor. Buying is a
    wallet action by the user — this tool only reads."""
    return _j(client.get(f"/stamps/{stamp_id}/dispensers", _page(limit, page)))


@mcp.tool()
def dispensers_by_address(address: str, status: Optional[str] = None,
                          limit: int = 50, page: int = 1) -> str:
    """All dispensers a Bitcoin address has opened, optionally filtered by
    status (open / closed). Useful to see what a seller currently lists."""
    p = _page(limit, page)
    p["status"] = status
    return _j(client.get(f"/stamps/dispensers/{address}", p))


@mcp.tool()
def stamp_activity(stamp_id: str, kind: str = "sends", limit: int = 50, page: int = 1) -> str:
    """Transfer history for a stamp. kind='sends' = Counterparty sends
    (owner to owner); kind='dispenses' = purchases from dispensers (with
    the BTC paid). Newest first."""
    kind = "dispenses" if str(kind).lower().startswith("disp") else "sends"
    return _j(client.get(f"/stamps/{stamp_id}/{kind}", _page(limit, page)))


@mcp.tool()
def stamps_in_block(block_index: Optional[int] = None) -> str:
    """Stamps minted in a block — the latest indexed block when
    block_index is omitted. Good for 'what just got stamped'."""
    path = f"/stamps/block/{int(block_index)}" if block_index else "/stamps/block"
    return _j(strip_heavy(client.get(path)))


@mcp.tool()
def wallet_stamps(address: str, sort_by: str = "DESC", limit: int = 50, page: int = 1) -> str:
    """Stamps held by a Bitcoin address, with per-stamp balance and, when
    available, value (sort_by: DESC/ASC by stamp, value_desc, value_asc,
    quantity_desc, recent_desc ...). Enhanced with market data by default."""
    p = _page(limit, page)
    p.update({"sortBy": sort_by, "enhanced": "true"})
    return _j(strip_heavy(client.get(f"/stamps/balance/{address}", p)))


@mcp.tool()
def wallet_balance(address: str, limit: int = 50, page: int = 1) -> str:
    """Combined view of a Bitcoin address: its BTC balance, stamps held
    (with UTXO binding info) and SRC-20 token balances, in one call."""
    return _j(strip_heavy(client.get(f"/balance/{address}", _page(limit, page))))


# ─────────────────────────── SRC-20 ───────────────────────────

@mcp.tool()
def search_src20(q: str, mintable_only: bool = False) -> str:
    """Search SRC-20 tokens by tick fragment. Returns tick, deploy tx,
    max_supply, total_minted, progress (%), holders, total_mints, and the
    per-mint limit. mintable_only=True keeps tokens still under 100%."""
    return _j(client.get("/src20/search", {"q": q, "mintable_only": "true" if mintable_only else None}))


@mcp.tool()
def list_src20_deploys(page: int = 1, limit: int = 20) -> str:
    """Recent SRC-20 DEPLOY transactions (newest first): tick, max, lim,
    decimals, creator, block and time, deploy stamp URL. For a ranked
    market view use src20_market; for mint progress use get_src20."""
    p = _page(limit, page)
    p["op"] = "DEPLOY"
    return _j(client.get("/src20/tick", p))


@mcp.tool()
def get_src20(tick: str) -> str:
    """Everything about one SRC-20 token in one call: the DEPLOY record
    (max supply, per-mint limit, decimals, creator, block), mint status
    (total_minted, progress %, total_mints, holders), and market data
    (price in BTC/USD, market cap, 24h volume, 24h/7d/30d change, primary
    exchange, data_quality_score). 7d/30d/total volume are often 0 or
    null — the upstream exchanges do not publish them; do not read a zero
    there as 'no trading'."""
    t = tick.strip()
    deploy = client.get(f"/src20/tick/{t}/deploy")
    mint = client.get(f"/src20/tick/{t}/mintData")
    market = client.get(f"/src20/market/{t}")
    return _j({"tick": t, "deploy": deploy, "mint": mint, "market": market,
               "note": "volume_7d/30d/total: frequently 0/null upstream (exchange APIs publish 24h only); floor_price_btc null = no open dispenser"})


@mcp.tool()
def src20_market(tick: Optional[str] = None, sort: str = "market_cap_usd",
                 order: str = "desc", limit: int = 25, page: int = 1) -> str:
    """SRC-20 market data. With `tick`: that token. Without: a ranked list
    (sort: market_cap_usd | volume_24h_btc | price_change_24h_percent;
    order asc/desc). Fields: price BTC/USD, floor (from dispensers),
    market cap, 24h volume, holder count, circulating supply, 24h/7d/30d
    change, primary exchange, exchange sources, data_quality_score (0-10),
    last_updated. Multi-period volumes are unreliable upstream (often 0)."""
    if tick:
        return _j(client.get(f"/src20/market/{tick.strip()}"))
    p = _page(limit, page)
    p.update({"sort": sort, "order": order})
    return _j(client.get("/src20/market", p))


@mcp.tool()
def src20_balance(address: str, tick: Optional[str] = None, limit: int = 100, page: int = 1) -> str:
    """SRC-20 token balances of a Bitcoin address — all ticks, or one
    tick when given. Amounts are token units (see the deploy's decimals)."""
    if tick:
        return _j(client.get(f"/src20/balance/{address}/{tick.strip()}"))
    return _j(client.get(f"/src20/balance/{address}", _page(limit, page)))


@mcp.tool()
def src20_holders(tick: str, limit: int = 100, page: int = 1) -> str:
    """Holder snapshot for an SRC-20 tick at the current block: address and
    amount, largest first. Use for concentration checks (top-10 share)."""
    return _j(client.get(f"/src20/balance/snapshot/{tick.strip()}", _page(limit, page)))


@mcp.tool()
def src20_transactions(tick: Optional[str] = None, op: Optional[str] = None,
                       block_index: Optional[int] = None, limit: int = 25, page: int = 1) -> str:
    """Valid SRC-20 transactions (DEPLOY / MINT / TRANSFER), newest first.
    Filter by tick, by op, and/or by block_index. Rows carry creator,
    destination, amt, tick, stamp number, block_time."""
    p = _page(limit, page)
    opv = op.upper() if op else None
    if block_index and tick:
        p["op"] = opv
        return _j(client.get(f"/src20/block/{int(block_index)}/{tick.strip()}", p))
    if block_index:
        p["op"] = opv
        return _j(client.get(f"/src20/block/{int(block_index)}", p))
    if tick:
        p["op"] = opv or "MINT"
        return _j(client.get(f"/src20/tick/{tick.strip()}", p))
    if opv:
        return _j(client.get(f"/src20/{opv}", p))
    return _j(client.get("/src20", p))


@mcp.tool()
def src20_tx(tx_hash: str) -> str:
    """Decode one SRC-20 transaction by its Bitcoin tx hash: op, tick,
    amounts, creator, destination, validity, block."""
    return _j(client.get(f"/src20/tx/{tx_hash.strip()}"))


# ─────────────────────────── SRC-101 (Bitcoin Name Service) ───────────────────────────

@mcp.tool()
def src101_deploys(page: int = 1, limit: int = 20) -> str:
    """SRC-101 deployments — the name-service roots (e.g. BitNameService
    'btc' names). Each row: deploy tx hash, root/tick, name, pricing
    tiers (pri), mint limits, image base URL, creator."""
    return _j(client.get("/src101", _page(limit, page)))


@mcp.tool()
def src101_wallet(address: str, deploy_hash: Optional[str] = None) -> str:
    """SRC-101 names (Bitcoin Name Service tokens) held by an address.
    With deploy_hash: names under that specific root (primary name first).
    Without: every SRC-101 balance the indexer has for the address."""
    if deploy_hash:
        return _j(client.get(f"/src101/{deploy_hash.strip()}/address/{address}", {"prim": "true"}))
    return _j(client.get(f"/src101/balance/{address}"))


# ─────────────────────────── collections ───────────────────────────

@mcp.tool()
def list_collections(page: int = 1, limit: int = 25) -> str:
    """Stamp collections: id, name, description, creators, stamp numbers,
    stamp_count, total_editions."""
    return _j(client.get("/collections", _page(limit, page)))


@mcp.tool()
def get_collection(collection: str, include_market_data: bool = True) -> str:
    """One collection by id (hex) or by name, with its stamps and — when
    include_market_data — floor price, volume and holder metrics."""
    c = collection.strip()
    is_id = len(c) == 32 and all(ch in "0123456789abcdefABCDEF" for ch in c)
    if is_id:
        return _j(client.get(f"/collections/{c}", {"includeMarketData": "true" if include_market_data else "false"}))
    return _j(client.get(f"/collections/by-name/{c}"))


# ─────────────────────────── entrypoint ───────────────────────────

_LANDING = f"""<!doctype html><html><head><meta charset=utf-8>
<meta name=viewport content='width=device-width,initial-scale=1'>
<title>Bitcoin Stamps MCP</title>
<meta property='og:title' content='Bitcoin Stamps — MCP server'>
<meta property='og:description' content='{TOOL_COUNT} read-only tools over the stampchain.io API for any AI agent: stamps, SRC-20, SRC-101, collections, dispensers, wallets. No keys, cannot touch a wallet.'>
<style>body{{background:#0b0d10;color:#e6edf3;font:16px/1.65 ui-monospace,Menlo,monospace;max-width:46rem;margin:6vh auto;padding:0 1.25rem}}
h1{{font-size:1.5rem;color:#f7931a}}code,pre{{background:#141922;border:1px solid #2a3140;border-radius:6px}}code{{padding:.15em .4em}}pre{{padding:1rem;overflow-x:auto}}a{{color:#58a6ff}}.n{{color:#8b949e}}</style></head><body>
<h1>Bitcoin Stamps — MCP endpoint</h1>
<p>This URL speaks the <a href='https://modelcontextprotocol.io'>Model Context Protocol</a> to AI agents:
<b>{TOOL_COUNT} read-only tools</b> over the <a href='https://stampchain.io'>stampchain.io</a> explorer API — stamps, SRC-20 tokens
and market data, SRC-101 names, collections, dispensers and wallet balances. No keys. It cannot sign, build or send a transaction.</p>
<p>Point any MCP client at this URL with <code>/mcp</code> appended, or run it locally:</p><pre>pip install stampchain-mcp
stampchain-mcp</pre>
<p class=n>Source: <a href='https://github.com/sailorpepe/stampchain-mcp'>github.com/sailorpepe/stampchain-mcp</a> · MIT · built for the stampchain.io community. v{__version__}</p>
</body></html>"""


def main():
    transport = os.getenv("STAMPCHAIN_MCP_TRANSPORT", "stdio")
    logger.info(f"stampchain-mcp v{__version__} starting (API {client.base_url}, transport {transport})")
    if transport == "stdio":
        mcp.run()
        return
    import uvicorn
    from starlette.applications import Starlette
    from starlette.responses import HTMLResponse
    from starlette.routing import Mount, Route
    inner = mcp.http_app(path="/mcp")

    async def landing(request):
        return HTMLResponse(_LANDING)

    app = Starlette(routes=[Route("/", landing), Mount("/", app=inner)], lifespan=inner.lifespan)
    uvicorn.run(app, host=os.getenv("STAMPCHAIN_MCP_HOST", "127.0.0.1"),
                port=int(os.getenv("STAMPCHAIN_MCP_PORT", "8791")), log_level="info")


if __name__ == "__main__":
    main()
