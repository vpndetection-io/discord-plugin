# Changelog

What each release changed for you, newest first. Each line is a commit's summary, linked to its full description and diff.

## 1.0.5 - 2026-12-23

### Fixes

- discord.py: read every X-Forwarded-For line, so a member behind a proxy that adds its own can't choose the address looked up ([`94d48e5`](https://github.com/vpndetection-io/discord-plugin/commit/94d48e570c7b16bfa9590cf7eed69823070e2037))
- discord.py: start when TRUST_PROXY is unset ([`94d48e5`](https://github.com/vpndetection-io/discord-plugin/commit/94d48e570c7b16bfa9590cf7eed69823070e2037))
- discord.js: carry on after a button press Discord refuses, and stop when the port is taken ([`94d48e5`](https://github.com/vpndetection-io/discord-plugin/commit/94d48e570c7b16bfa9590cf7eed69823070e2037))
- Post to the moderators once for each verdict when a member reloads their link ([`94d48e5`](https://github.com/vpndetection-io/discord-plugin/commit/94d48e570c7b16bfa9590cf7eed69823070e2037))

## 1.0.4 - 2026-12-23

### Fixes

- Count ISP proxies as proxies ([`5fc3cd7`](https://github.com/vpndetection-io/discord-plugin/commit/5fc3cd72143ac49b481d8d18d957236554d1239a))
- Say a member went unchecked when the page saw a private address ([`aa3c602`](https://github.com/vpndetection-io/discord-plugin/commit/aa3c602d8f686f5b8bcc95dc056c3b350dc11408))

## 1.0.3 - 2026-12-23

### Fixes

- Take vpndetection-express 3.0.5, vpndetection 6.2.3, and 6.3.4 on PyPI ([`80c7843`](https://github.com/vpndetection-io/discord-plugin/commit/80c7843486f8b06050852e16a3973dc7ede03827))

## 1.0.2 - 2026-12-22

### Fixes

- Take vpndetection-express 3.0.4, vpndetection 6.2.2, and 6.3.3 on PyPI ([`d10e7d0`](https://github.com/vpndetection-io/discord-plugin/commit/d10e7d0dd87a1faf471f255e8c7440a3c6c6290e))

## 1.0.1 - 2026-12-19

### Fixes

- discord.js: take vpndetection-express 3.0.3 and vpndetection 6.2.1 ([`86909f2`](https://github.com/vpndetection-io/discord-plugin/commit/86909f298cb9edc83bb637cebd8745b811a050c7))

## 1.0.0 - 2026-12-17

### Features

- Give a Discord member a role only once a page has checked their address for a VPN, Tor or a proxy, with a discord.js bot on the Express middleware ([`45a6ff1`](https://github.com/vpndetection-io/discord-plugin/commit/45a6ff1031169075202a815dab6bbf8de1dfeaea))
- The same for discord.py, its page served from the bot's own loop ([`3756edb`](https://github.com/vpndetection-io/discord-plugin/commit/3756edbd3dd38e08dac6d2608ccbf1ddc7470612))
