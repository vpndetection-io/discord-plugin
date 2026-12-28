"""The link signing, the decision and the Discord calls behind the verification page."""

import base64
import hashlib
import hmac
import ipaddress
import os
import re
import time

import discord
import httpx
from discord.http import handle_message_parameters

# The example's own version, held to CHANGELOG.md's newest by check.sh. The User-Agent names it first.
VERSION = "1.1.1"
USER_AGENT = f"vpndetection-discord/{VERSION}"

# The two kinds a phone with a proxy app is seen as. The others are servers, on whatever network.
PHONE_FLAGS = ("is_resproxy", "is_mobproxy")

# Each signal a server can refuse, the flags that raise it, and how a message names it.
SIGNALS = {
    "vpn": (("is_vpn",), "a VPN"),
    "tor": (("is_tor",), "Tor"),
    "relay": (("is_relay",), "a privacy relay"),
    "proxy": (("is_dcproxy", "is_ispproxy", "is_pubproxy", *PHONE_FLAGS), "a proxy"),
    "phoneproxy": (PHONE_FLAGS, "a proxy on a phone network"),
    "hosting": (("is_hosting",), "a hosting network"),
}

# Many addresses of iCloud Private Relay and company gateways are on hosting networks or seen in proxy pools as well, so
# neither counts against a relay: `relay` alone says what becomes of its people.
NOT_FOR_RELAYS = {"hosting", "proxy", "phoneproxy"}

# A relay (iCloud Private Relay, a browser's built-in proxy) is a privacy feature, not a way round a ban,
# so it is allowed unless a server refuses it. So is hosting, where cloud desktops connect from.
DEFAULT_REFUSE = ("vpn", "tor", "proxy")

# TRUST_PROXY takes addresses and ranges, and "loopback" for a proxy on the same machine, as Express does.
LOOPBACK = {"loopback": [ipaddress.ip_network("127.0.0.0/8"), ipaddress.ip_network("::1/128")]}

# How long a link works once the bot hands it out.
LINK_TTL_S = 15 * 60


def read_network(name):
    network = ipaddress.ip_network(name, strict=False)
    # ::ffff:10.0.0.5 is an IPv4 address, as client_address reads each hop.
    mapped = getattr(network.network_address, "ipv4_mapped", None)
    if mapped and network.prefixlen >= 96:
        return ipaddress.ip_network((mapped, network.prefixlen - 96), strict=False)
    return network


def read_settings(env=os.environ):
    def need(name):
        value = env.get(name, "").strip()
        if not value:
            raise SystemExit(f"{name} is not set")
        return value

    refuse = tuple(s.strip() for s in env.get("VPNDETECTION_REFUSE", "").split(",") if s.strip()) or DEFAULT_REFUSE
    unknown = [s for s in refuse if s not in SIGNALS]
    if unknown:
        raise SystemExit(f"VPNDETECTION_REFUSE names {', '.join(unknown)}; it takes {', '.join(SIGNALS)}")
    trust = [n.strip() for n in (env.get("TRUST_PROXY", "").strip() or "loopback").split(",") if n.strip()]
    try:
        trusted = [n for name in trust for n in LOOPBACK.get(name) or [read_network(name)]]
    except ValueError as err:
        raise SystemExit(f"TRUST_PROXY takes loopback, addresses and ranges: {err}") from None
    # Addresses far apart in IPv4 and in IPv6, which only ranges of the whole internet hold together.
    for addresses in ("8.8.8.8", "203.0.113.1"), ("2001:4860::1", "2600::1", "2a00::1"):
        if all(any(ipaddress.ip_address(address) in network for network in trusted) for address in addresses):
            raise SystemExit("TRUST_PROXY is every address, so a member could choose the one looked up")
    port = env.get("PORT", "").strip() or "3000"
    if not re.fullmatch(r"[0-9]{1,5}", port) or not 0 < int(port) < 65536:
        raise SystemExit(f"PORT is {port}, not a port")
    return {
        "api_key": env.get("VPNDETECTION_API_KEY", "").strip(),
        "token": need("DISCORD_TOKEN"),
        "guild_id": int(need("GUILD_ID")),
        "role_id": int(need("VERIFIED_ROLE_ID")),
        "mod_channel_id": int(need("MOD_CHANNEL_ID")),
        "secret": need("LINK_SECRET"),
        "public_url": need("PUBLIC_URL").rstrip("/"),
        "port": int(port),
        "trust_proxy": trusted,
        "refuse": refuse,
    }


class NamedTransport(httpx.AsyncBaseTransport):
    """Names this example ahead of the SDK's own name, which the SDK sets before a transport sees it."""

    def __init__(self, inner=None):
        self._inner = inner or httpx.AsyncHTTPTransport()

    async def handle_async_request(self, request):
        request.headers["User-Agent"] = f"{USER_AGENT} {request.headers.get('User-Agent', '')}".strip()
        return await self._inner.handle_async_request(request)

    async def aclose(self):
        await self._inner.aclose()


def make_link(settings, user_id, now=None):
    """A link names one member and expires, signed so that nobody verifies someone else."""
    expires = int((now if now is not None else time.time()) + LINK_TTL_S)
    return f"{settings['public_url']}/verify?u={user_id}&e={expires}&s={_sign(settings['secret'], user_id, expires)}"


def read_link(secret, query, now=None):
    u, e, s = query.get("u", ""), query.get("e", ""), query.get("s", "")
    if not re.fullmatch(r"\d{17,20}", u) or not re.fullmatch(r"\d+", e):
        return None
    left = int(e) - (now if now is not None else time.time())
    # The Node.js version signs milliseconds, which would read here as a link that lasts for ages.
    if left < 0 or left > 2 * LINK_TTL_S:
        return None
    return int(u) if hmac.compare_digest(_sign(secret, u, e), s) else None


def _sign(secret, user_id, expires):
    digest = hmac.new(secret.encode(), f"{user_id}.{expires}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def without_port(entry):
    """The address in one entry of X-Forwarded-For, which some proxies, Azure's Application Gateway among them, write
    with a port, and an IPv6 one in brackets."""
    written = re.fullmatch(r"\[([^\]]+)\](?::\d+)?|(\d+(?:\.\d+){3}):\d+", entry)
    return written.group(1) or written.group(2) if written else entry


def client_address(peer, forwarded, trusted):
    """The member's address: the peer, or, when the peer is a proxy TRUST_PROXY names, X-Forwarded-For
    walked from the right past each such proxy. A member's own copy of the header is never read."""
    hops = [peer] + [without_port(h.strip()) for h in reversed((forwarded or "").split(",")) if h.strip()]
    for hop in hops:
        try:
            address = ipaddress.ip_address(hop)
            # A dual-stack proxy names its IPv4 neighbor as ::ffff:10.0.0.5.
            address = getattr(address, "ipv4_mapped", None) or address
        except ValueError:
            return None
        if not any(address in network for network in trusted):
            return hop
    return hops[-1]


def decide(result, refuse):
    """The first refused signal the answer raises, else the refused ones it can't speak for: a flag the
    key doesn't answer is unknown, never clean, and refuses nothing."""

    phone = getattr(result, "is_carrier", None) is True

    def counts(signal):
        return not (getattr(result, "is_relay", None) and signal in NOT_FOR_RELAYS)

    # A phone network puts thousands of people behind one address, and one phone with a proxy app marks it for all of
    # them, so there `proxy` leaves the two kinds a phone can be to `phoneproxy`.
    def raised(signal):
        if not counts(signal) or (signal == "phoneproxy" and not phone):
            return False
        elsewhere = PHONE_FLAGS if signal == "proxy" and phone else ()
        return any(getattr(result, flag, None) is True for flag in SIGNALS[signal][0] if flag not in elsewhere)

    # A phone's proxy needs to know the phone networks too, unless no such proxy was seen.
    def unanswered(signal):
        if not counts(signal):
            return False
        flags = [getattr(result, flag, None) for flag in SIGNALS[signal][0]]
        if signal == "phoneproxy" and getattr(result, "is_carrier", None) is None:
            return any(flag is not False for flag in flags)
        return all(flag is None for flag in flags)

    for signal in refuse:
        if raised(signal):
            return {"refuse": True, "signal": signal, "label": SIGNALS[signal][1]}
    return {
        "refuse": False,
        "allowed": [s for s in SIGNALS if s not in refuse and raised(s)],
        "unanswered": [s for s in refuse if unanswered(s)],
    }


def judge(settings, result, error):
    """What one visit to the page comes to: whether the member is refused, what a refused one reads, and the note the
    moderators get. A lookup that didn't run verifies the member, and the note says so."""
    if result is None:
        kind = getattr(error, "kind", None) or "no address"
        return {"refuse": False, "note": f"verified unchecked: the lookup failed ({kind})"}
    # The address of a proxy TRUST_PROXY doesn't name, never a member's: it would pass every check.
    if result.is_bogon:
        note = "verified unchecked: the page saw a private address, so set TRUST_PROXY to your proxy"
        return {"refuse": False, "note": note}
    verdict = decide(result, settings["refuse"])
    if verdict["refuse"]:
        vpn = getattr(result, "vpn", None) if verdict["signal"] == "vpn" else None
        provider = f" ({vpn.provider})" if vpn is not None and getattr(vpn, "provider", None) else ""
        return {
            "refuse": True,
            "member": f"You're connected through {verdict['label']}. Turn it off, then open your link again.",
            "note": f"refused: connected through {verdict['label']}{provider}",
        }
    through = " and ".join(SIGNALS[s][1] for s in verdict["allowed"])
    unchecked = " or ".join(SIGNALS[s][1] for s in verdict["unanswered"])
    note = "verified"
    if through:
        note += f", through {through}, which is allowed"
    if unchecked:
        note += f", not checked for {unchecked}"
    return {"refuse": False, "note": note}


async def settle(http, settings, user_id, verdict):
    """Grants the role or withholds it, and tells the mod channel either way.
    Answers whether the channel knows. The address itself is never posted: moderators see the verdict and the
    provider, not where the member is."""
    note = verdict["note"]
    if not verdict["refuse"]:
        await http.add_role(settings["guild_id"], user_id, settings["role_id"], reason=f"{USER_AGENT}: {note}")
    try:
        message = handle_message_parameters(
            content=f"<@{user_id}> {note}", allowed_mentions=discord.AllowedMentions.none(),
        )
        with message as params:
            await http.send_message(settings["mod_channel_id"], params=params)
    except Exception as err:  # The member is already settled, whatever became of the note.
        print(f"couldn't post to the mod channel: {err}")
        return False
    return True


async def restore(http, settings, user_id, verdict, owed=False):
    """A link opened again after it verified the member. One who left and rejoined has lost the role and gets it back,
    and so does one a moderator took it from, so the mod channel hears of it. Answers whether it did, or had nothing to
    hear. `owed` is a message of an earlier open that Discord didn't take."""
    member = await http.get_member(settings["guild_id"], user_id)
    if not owed and str(settings["role_id"]) in member["roles"]:
        return True
    note = f"{verdict['note']} again by the same link: they had lost the role"
    return await settle(http, settings, user_id, {"refuse": False, "note": note})
