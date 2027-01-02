import asyncio
import ipaddress
import itertools
import json
import time
import unittest
from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace
from urllib.parse import urlsplit

import aiohttp
import discord.http
from aiohttp import web
from aiohttp.test_utils import TestServer
from vpndetection.aio import AsyncVPNDetection

from main import new_client
from page import create_app
from verify import VERSION, NamedTransport, _sign, client_address, decide, make_link, read_link, read_settings

MEMBER = 123456789012345678
SETTINGS = {
    "guild_id": 111111111111111111, "role_id": 222222222222222222, "mod_channel_id": 333333333333333333,
    "secret": "test-secret", "public_url": "http://page", "refuse": ("vpn", "tor", "proxy"),
}

# Answers by address, as the API would, each holding every member either brand's client requires.
BASE = {
    "is_bogon": False, "is_vpn": False, "is_tor": False, "is_relay": False, "is_anycast": False,
    "tor": {}, "relay": {}, "hostname": "",
    "location": {
        "continent": "NA", "continent_name": "North America", "country": "US", "country_name": "United States",
        "timezone": "America/Chicago", "currency_code": "USD", "currency_name": "US Dollar",
        "currency_symbol": "$", "flag_emoji": "", "flag_unicode": "",
    },
    "asn": {
        "asn": 64500, "name": "Example", "domain": "example.com", "prefix": "192.0.2.0/24", "country": "US",
        "rpki_status": "valid",
    },
}
# What a paid plan's answer adds to a free key's.
PAID = {
    "is_hosting": False, "is_resproxy": False, "is_dcproxy": False, "is_ispproxy": False, "is_mobproxy": False,
    "is_pubproxy": False, "is_carrier": False,
}
ANSWERS = {
    "45.83.91.1": {**PAID, "is_vpn": True, "vpn": {"provider": "nordvpn"}},
    "185.220.101.1": {**PAID, "is_tor": True},
    "172.225.0.1": {**PAID, "is_relay": True, "is_hosting": True, "is_resproxy": True},
    "172.58.0.1": {**PAID, "is_carrier": True, "is_mobproxy": True},
    "172.58.0.2": {**PAID, "is_carrier": True, "is_ispproxy": True},
    "172.58.0.3": {**{k: v for k, v in PAID.items() if k != "is_carrier"}, "is_mobproxy": True},
    "172.58.0.4": {**PAID, "is_carrier": True, "is_pubproxy": True},
    "8.8.8.8": PAID,
    "73.15.1.2": {},
}
GIVEN_BACK = f"<@{MEMBER}> verified again by the same link: they had lost the role"


class PageTest(unittest.IsolatedAsyncioTestCase):
    # A link of its own for each test, since the page remembers what each came to.
    links = itertools.count()

    async def asyncSetUp(self):
        self.calls = []
        self.api_down = False
        self.role_fails = False
        # Who holds the role, as Discord keeps it, and whether it answers what a member holds.
        self.roles = []
        self.member_fails = False
        self.post_fails = False
        # Cleared while Discord holds messages up.
        self.messages_pass = asyncio.Event()
        self.messages_pass.set()
        self.link = make_link(SETTINGS, MEMBER, time.time() + next(self.links))
        # A stand-in for Discord's REST API, recording each call. It answers a role grant 204 with no
        # body, as Discord does, and a message with the message.
        discord_app = web.Application()
        discord_app.router.add_route("*", "/{tail:.*}", self.discord)
        self.discord_server = TestServer(discord_app, host="127.0.0.1")
        await self.discord_server.start_server()
        api_app = web.Application()
        api_app.router.add_get("/{tail:.*}", self.api)
        self.api_server = TestServer(api_app, host="127.0.0.1")
        await self.api_server.start_server()

        discord.http.Route.BASE = f"http://127.0.0.1:{self.discord_server.port}/api/v10"
        self.http = discord.http.HTTPClient(asyncio.get_running_loop())
        await self.http.static_login("test")
        self.calls.clear()
        self.lookups = AsyncVPNDetection(
            "test", base_url=f"http://127.0.0.1:{self.api_server.port}", cache=False, retries=0,
            transport=NamedTransport(),
        )
        self.settings = {**SETTINGS, "trust_proxy": [ipaddress.ip_network("127.0.0.0/8")]}
        self.page = TestServer(create_app(self.settings, self.http, self.lookups), host="127.0.0.1")
        await self.page.start_server()
        self.client = aiohttp.ClientSession()

    async def asyncTearDown(self):
        await self.client.close()
        await self.http.close()
        await self.lookups.aclose()
        for server in (self.page, self.api_server, self.discord_server):
            await server.close()

    async def discord(self, request):
        body = await request.json() if request.can_read_body else None
        self.calls.append({"method": request.method, "path": request.path, "body": body})
        if request.path.endswith("/users/@me"):
            return web.json_response({"id": "1", "username": "bot", "discriminator": "0", "avatar": None})
        if request.method == "GET":
            # discord.py reads a body as JSON only under this very type, which Discord sends, with no charset after it.
            return web.Response(body=json.dumps({"roles": self.roles}), status=403 if self.member_fails else 200,
                                headers={"Content-Type": "application/json"})
        if request.method == "PUT":
            # "applied": Discord gives the role and still answers with an error.
            if not self.role_fails or self.role_fails == "applied":
                self.roles = [str(SETTINGS["role_id"])]
            status = 403 if self.role_fails else 204
            self.role_fails = self.role_fails is True
            return web.Response(status=status)
        status = 403 if self.post_fails else 200
        self.post_fails = self.post_fails is True
        await self.messages_pass.wait()
        return web.json_response({"id": "1"}, status=status)

    async def api(self, request):
        ip = request.path.rsplit("/", 1)[-1]
        self.calls.append({"method": "LOOKUP", "ip": ip, "agent": request.headers.get("User-Agent")})
        if self.api_down:
            return web.Response(status=500)
        return web.json_response({**BASE, "ip": ip, **ANSWERS.get(ip, {})})

    async def open(self, *forwarded, link=None):
        """Visits a link, and waits until no call has come for a while: the page answers before the mod channel hears of it."""
        answer = await self.visit(*forwarded, link=link)
        seen = -1
        while seen != len(self.calls):
            seen = len(self.calls)
            await asyncio.sleep(0.06)
        return answer

    async def visit(self, *forwarded, link=None):
        """Opens a link as the page's proxy passes it on, with a line of X-Forwarded-For for each of `forwarded`."""
        url = urlsplit(link or self.link)
        target = f"http://127.0.0.1:{self.page.port}{url.path}?{url.query}"
        async with self.client.get(target, headers=[("X-Forwarded-For", line) for line in forwarded]) as res:
            return res.status, await res.text()

    def role_call(self):
        return next((c for c in self.calls if c["method"] == "PUT"), None)

    def mod_post(self):
        path = f"/api/v10/channels/{SETTINGS['mod_channel_id']}/messages"
        return next((c for c in self.calls if c["method"] == "POST" and c["path"] == path), None)

    async def test_clean_address_gets_the_role_and_the_mod_channel_hears_it(self):
        status, text = await self.open("8.8.8.8")
        self.assertEqual(status, 200)
        self.assertIn("verified", text)
        want = f"/api/v10/guilds/{SETTINGS['guild_id']}/members/{MEMBER}/roles/{SETTINGS['role_id']}"
        self.assertEqual(self.role_call()["path"], want)
        self.assertEqual(self.mod_post()["body"]["content"], f"<@{MEMBER}> verified")
        self.assertEqual(self.mod_post()["body"]["allowed_mentions"]["parse"], [])
        agent = next(c for c in self.calls if c["method"] == "LOOKUP")["agent"]
        self.assertTrue(agent.startswith(f"vpndetection-discord/{VERSION} vpndetection-python/"), agent)

    async def test_vpn_is_refused_and_the_mod_channel_names_its_provider_but_never_the_address(self):
        status, text = await self.open("45.83.91.1")
        self.assertEqual(status, 403)
        self.assertIn("a VPN", text)
        self.assertIsNone(self.role_call())
        want = f"<@{MEMBER}> refused: connected through a VPN (nordvpn)"
        self.assertEqual(self.mod_post()["body"]["content"], want)

    async def test_tor_is_refused(self):
        self.assertEqual((await self.open("185.220.101.1"))[0], 403)
        self.assertIsNone(self.role_call())
        self.assertTrue(self.mod_post()["body"]["content"].endswith("refused: connected through Tor"))

    async def test_privacy_relay_is_allowed_and_said_so(self):
        self.assertEqual((await self.open("172.225.0.1"))[0], 200)
        self.assertIsNotNone(self.role_call())
        self.assertTrue(self.mod_post()["body"]["content"].endswith("verified, through a privacy relay, which is allowed"))

    async def test_address_a_member_writes_is_never_the_one_checked(self):
        self.assertEqual((await self.open("8.8.8.8, 45.83.91.1"))[0], 403)
        self.assertEqual((await self.open("8.8.8.8", "45.83.91.1"))[0], 403)

    async def test_private_address_is_not_checked_and_the_mod_channel_hears_what_to_set(self):
        self.assertEqual((await self.open("172.17.0.1"))[0], 200)
        want = "verified unchecked: the page saw a private address, so set TRUST_PROXY"
        self.assertIn(want, self.mod_post()["body"]["content"])

    async def test_reloading_a_link_tells_discord_nothing_new_until_the_verdict_changes(self):
        await asyncio.gather(*(self.open("45.83.91.1") for _ in range(3)))
        self.assertEqual((await self.open("45.83.91.1"))[0], 403)
        self.assertEqual(len([c for c in self.calls if c["method"] == "POST"]), 1)
        self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.assertEqual(len([c for c in self.calls if c["method"] == "POST"]), 2)
        self.assertIsNotNone(self.role_call())

    def notes(self):
        return [c["body"]["content"] for c in self.calls if c["method"] == "POST"]

    def grants(self):
        return len([c for c in self.calls if c["method"] == "PUT"])

    async def test_member_who_lost_the_role_gets_it_back_from_the_same_link_and_the_mod_channel_hears_it(self):
        self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.assertEqual(self.grants(), 1, "a reload changes nothing")
        self.roles = []
        self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.assertEqual(self.grants(), 2)
        self.assertEqual(self.notes(), [f"<@{MEMBER}> verified", GIVEN_BACK])

    async def test_opens_at_once_after_the_role_was_taken_give_it_back_and_say_so_once(self):
        self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.roles = []
        await asyncio.gather(*(self.open("8.8.8.8") for _ in range(3)))
        self.assertEqual(self.grants(), 2)
        self.assertEqual(self.notes(), [f"<@{MEMBER}> verified", GIVEN_BACK])

    async def test_the_mod_channel_hears_of_a_role_given_back_though_discord_did_not_take_the_first_message_of_it(self):
        self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.roles = []
        self.post_fails = "once"
        with redirect_stdout(StringIO()):
            for _ in range(3):
                self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.assertEqual(self.notes(), [f"<@{MEMBER}> verified", GIVEN_BACK, GIVEN_BACK])

    async def test_a_role_given_back_is_told_once_where_the_channel_never_heard_of_the_first(self):
        self.post_fails = "once"
        with redirect_stdout(StringIO()):
            self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.roles = []
        self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.assertEqual(self.roles, [str(SETTINGS["role_id"])])
        self.assertEqual(self.notes(), [f"<@{MEMBER}> verified"] * 2)

    async def test_a_role_given_back_after_discord_failed_to_say_what_the_member_holds_is_still_told_as_given_back(self):
        self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.roles = []
        self.member_fails = True
        with redirect_stdout(StringIO()):
            self.assertEqual((await self.open("8.8.8.8"))[0], 502)
        self.member_fails = False
        self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.assertEqual(self.notes(), [f"<@{MEMBER}> verified", GIVEN_BACK])

    async def test_a_role_given_back_by_a_call_that_answered_with_an_error_is_still_told(self):
        self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.roles = []
        self.role_fails = "applied"
        with redirect_stdout(StringIO()):
            self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.assertEqual(self.notes(), [f"<@{MEMBER}> verified", GIVEN_BACK])

    async def test_an_untold_role_given_back_is_told_at_the_next_open_whatever_that_one_comes_to(self):
        self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.roles = []
        self.post_fails = "once"
        with redirect_stdout(StringIO()):
            self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        for _ in range(2):
            self.assertEqual((await self.open("45.83.91.1"))[0], 403)
        refused = f"<@{MEMBER}> refused: connected through a VPN (nordvpn)"
        self.assertEqual(self.notes(), [f"<@{MEMBER}> verified", GIVEN_BACK, GIVEN_BACK, refused])

    async def test_a_role_discord_goes_on_refusing_is_never_told_as_given_back(self):
        self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.roles = []
        self.role_fails = True
        with redirect_stdout(StringIO()):
            for _ in range(2):
                self.assertEqual((await self.open("8.8.8.8"))[0], 502)
        self.assertEqual((await self.open("45.83.91.1"))[0], 403)
        self.assertNotIn(GIVEN_BACK, self.notes())

    async def test_a_refusal_is_told_though_discord_will_not_say_what_the_member_holds(self):
        self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.roles = []
        self.post_fails = "once"
        with redirect_stdout(StringIO()):
            self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.member_fails = True
        self.assertEqual((await self.open("45.83.91.1"))[0], 403)
        self.assertIn("refused: connected through a VPN", self.notes()[-1])

    async def test_a_role_the_link_did_not_give_is_never_told_as_given_back(self):
        self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.roles = []
        self.role_fails = "once"
        with redirect_stdout(StringIO()):
            self.assertEqual((await self.open("8.8.8.8"))[0], 502)
        self.roles = [str(SETTINGS["role_id"])]
        self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.assertEqual(self.notes(), [f"<@{MEMBER}> verified"])

    async def test_of_two_opens_at_once_a_refused_role_never_hides_the_other_from_the_moderators(self):
        self.role_fails = "once"
        with redirect_stdout(StringIO()):
            opened = await asyncio.gather(self.open("8.8.8.8"), self.open("8.8.8.8"))
        self.assertEqual(any(status == 200 for status, _ in opened), self.mod_post() is not None)
        self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.assertEqual(len([c for c in self.calls if c["method"] == "POST"]), 1)

    async def test_a_message_the_mod_channel_did_not_take_is_sent_again_at_the_next_open(self):
        self.post_fails = True
        with redirect_stdout(StringIO()):
            self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.post_fails = False
        for _ in range(2):
            self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.assertEqual(len([c for c in self.calls if c["method"] == "POST"]), 2)

    async def test_a_relay_is_refused_as_a_relay_alone(self):
        self.settings["refuse"] = ("proxy", "hosting")
        self.assertEqual((await self.open("172.225.0.1"))[0], 200)
        self.settings["refuse"] = ("proxy", "relay")
        self.assertEqual((await self.open("172.225.0.1"))[0], 403)

    async def test_a_proxy_on_a_phone_network_is_refused_as_phoneproxy_alone(self):
        self.assertEqual((await self.open("172.58.0.1"))[0], 200)
        want = "verified, through a proxy on a phone network, which is allowed"
        self.assertTrue(self.mod_post()["body"]["content"].endswith(want))
        self.assertEqual((await self.open("172.58.0.2"))[0], 403)
        self.assertEqual((await self.open("172.58.0.4"))[0], 200)
        self.assertEqual(decide(SimpleNamespace(is_carrier=True, is_dcproxy=True), ("proxy",))["signal"], "proxy")
        self.settings["refuse"] = ("vpn", "tor", "proxy", "phoneproxy")
        self.calls.clear()
        self.assertEqual((await self.open("172.58.0.1"))[0], 403)
        self.assertTrue(self.mod_post()["body"]["content"].endswith("connected through a proxy on a phone network"))
        self.assertEqual((await self.open("172.58.0.4"))[0], 403)

    async def test_the_note_names_what_the_keys_answer_left_unchecked(self):
        self.assertEqual((await self.open("73.15.1.2"))[0], 200)
        self.assertTrue(self.mod_post()["body"]["content"].endswith("> verified, not checked for a proxy"))

    async def test_phoneproxy_goes_unchecked_where_the_answer_does_not_say_which_networks_are_phones(self):
        self.settings["refuse"] = ("phoneproxy",)
        self.assertEqual((await self.open("172.58.0.3"))[0], 200)
        self.assertTrue(self.mod_post()["body"]["content"].endswith(", not checked for a proxy on a phone network"))

    async def test_an_address_a_proxy_writes_with_its_port_is_looked_up_without_it(self):
        self.assertEqual((await self.open("45.83.91.1:52110"))[0], 403)
        self.assertEqual(next(c for c in self.calls if c["method"] == "LOOKUP")["ip"], "45.83.91.1")

    async def test_a_member_who_turned_their_vpn_off_gets_the_role_while_discord_holds_up_the_first_message(self):
        self.messages_pass.clear()
        try:
            self.assertEqual((await asyncio.wait_for(self.open("45.83.91.1"), 5))[0], 403)
            self.assertEqual(len(self.notes()), 1)
            self.assertEqual((await asyncio.wait_for(self.visit("8.8.8.8"), 2))[0], 200)
            self.assertEqual(self.roles, [str(SETTINGS["role_id"])])
        finally:
            self.messages_pass.set()
        while len(self.notes()) < 2:
            await asyncio.sleep(0.01)
        self.assertEqual(self.notes()[1], f"<@{MEMBER}> verified")

    async def test_role_discord_refuses_to_grant_can_be_tried_again(self):
        self.role_fails = True
        with redirect_stdout(StringIO()):
            self.assertEqual((await self.open("8.8.8.8"))[0], 502)
        self.role_fails = False
        self.assertEqual((await self.open("8.8.8.8"))[0], 200)

    async def test_forged_someone_elses_or_expired_link_changes_nothing(self):
        forged = self.link.replace(f"u={MEMBER}", "u=987654321098765432")
        expired = make_link(SETTINGS, MEMBER, time.time() - 16 * 60)
        for link in (forged, expired, "http://page/verify"):
            self.assertEqual((await self.open("8.8.8.8", link=link))[0], 403, link)
        self.assertEqual(self.calls, [])

    async def test_failed_lookup_lets_the_member_in_and_says_it_went_unchecked(self):
        self.api_down = True
        self.assertEqual((await self.open("8.8.8.8"))[0], 200)
        self.assertIsNotNone(self.role_call())
        self.assertRegex(self.mod_post()["body"]["content"], r"verified unchecked: the lookup failed \(server_error\)$")


class SettingsTest(unittest.TestCase):
    def test_settings_take_their_defaults(self):
        read = read_settings({
            "DISCORD_TOKEN": "x", "GUILD_ID": "1", "VERIFIED_ROLE_ID": "2", "MOD_CHANNEL_ID": "3", "LINK_SECRET": "s",
            "PUBLIC_URL": "http://page",
        })
        self.assertEqual(read["refuse"], ("vpn", "tor", "proxy"))
        self.assertIn(ipaddress.ip_network("127.0.0.0/8"), read["trust_proxy"])
        self.assertEqual(read["port"], 3000)

    def test_a_blank_refuse_is_the_default_and_a_proxys_range_is_read_as_express_does(self):
        env = {
            "DISCORD_TOKEN": "x", "GUILD_ID": "1", "VERIFIED_ROLE_ID": "2", "MOD_CHANNEL_ID": "3", "LINK_SECRET": "s",
            "PUBLIC_URL": "http://page",
        }
        read = read_settings({**env, "VPNDETECTION_REFUSE": " ", "TRUST_PROXY": "loopback, 172.17.0.1/16"})
        self.assertEqual(read["refuse"], ("vpn", "tor", "proxy"))
        self.assertIn(ipaddress.ip_network("172.17.0.0/16"), read["trust_proxy"])
        mapped = read_settings({**env, "TRUST_PROXY": "::ffff:10.0.0.5"})["trust_proxy"]
        self.assertEqual(client_address("::ffff:10.0.0.5", "8.8.8.8", mapped), "8.8.8.8")
        with self.assertRaisesRegex(SystemExit, "TRUST_PROXY"):
            read_settings({**env, "TRUST_PROXY": "localhost"})

    def test_a_trust_proxy_that_adds_up_to_every_address_stops_the_start(self):
        env = {
            "DISCORD_TOKEN": "x", "GUILD_ID": "1", "VERIFIED_ROLE_ID": "2", "MOD_CHANNEL_ID": "3", "LINK_SECRET": "s",
            "PUBLIC_URL": "http://page",
        }
        every = ("0.0.0.0/0", "0.0.0.0/1, 128.0.0.0/1", "loopback, 2000::/3", "::/0", "::ffff:10.0.0.5/96")
        for trust in every:
            with self.subTest(trust), self.assertRaisesRegex(SystemExit, "TRUST_PROXY is every address"):
                read_settings({**env, "TRUST_PROXY": trust})
        read_settings({**env, "TRUST_PROXY": "loopback, 172.17.0.1/16, 2001:db8::1/64"})

    def test_the_bot_can_be_made(self):
        self.assertTrue(new_client().intents.guilds)

    def test_a_proxy_named_as_ipv4_in_ipv6_is_trusted_as_the_ipv4(self):
        trusted = [ipaddress.ip_network("127.0.0.0/8"), ipaddress.ip_network("10.0.0.0/8")]
        self.assertEqual(client_address("127.0.0.1", "8.8.8.8, ::ffff:10.0.0.5", trusted), "8.8.8.8")

    def test_an_address_written_with_a_port_is_read_without_it(self):
        trusted = [ipaddress.ip_network("127.0.0.0/8"), ipaddress.ip_network("10.0.0.0/8")]
        self.assertIsNone(client_address("127.0.0.1", "8.8.8.8, []:0", trusted))
        self.assertEqual(client_address("127.0.0.1", "8.8.8.8:52110, 10.0.0.5:443", trusted), "8.8.8.8")
        self.assertEqual(client_address("127.0.0.1", "[2001:db8::1]:52110", trusted), "2001:db8::1")
        self.assertEqual(client_address("127.0.0.1", "2001:db8::1", trusted), "2001:db8::1")
        self.assertIsNone(client_address("127.0.0.1", "[]", trusted))

    def test_a_link_the_node_version_signed_is_no_link_here(self):
        sent = int(time.time() + 600) * 1000
        query = {"u": str(MEMBER), "e": str(sent), "s": _sign("s", MEMBER, sent)}
        self.assertIsNone(read_link("s", query))


class DecideTest(unittest.TestCase):
    def test_phoneproxy_is_answered_where_no_such_proxy_was_seen(self):
        result = SimpleNamespace(is_resproxy=False, is_mobproxy=False, is_pubproxy=False)
        self.assertEqual(decide(result, ("phoneproxy",))["unanswered"], [])

    def test_every_kind_of_proxy_is_a_proxy(self):
        for flag in ("is_resproxy", "is_dcproxy", "is_ispproxy", "is_mobproxy", "is_pubproxy"):
            self.assertEqual(decide(SimpleNamespace(**{flag: True}), ("proxy",))["signal"], "proxy", flag)


if __name__ == "__main__":
    unittest.main()
