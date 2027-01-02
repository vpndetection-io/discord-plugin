# Changelog

What each release changed for you, newest first. Each line is a commit's summary, linked to its full description and diff.

## 1.1.7 - 2027-01-02

### Fixes

- Give a member the role as soon as they open their link again without the VPN. The page used to wait until Discord had taken the moderators' message about the first try. ([`0379352`](https://github.com/vpndetection-io/discord-plugin/commit/0379352dfb0ae69c35101c44365ffaef1fc775e5))

## 1.1.6 - 2027-01-01

### Fixes

- Verify members on a phone network where one public proxy marks the address they all share. `proxy` no longer refuses a public proxy there, as it already let a residential or mobile one by. Datacenter and ISP proxies are still refused. The mod channel is told of each member let in this way, and adding `phoneproxy` to `VPNDETECTION_REFUSE` refuses them again ([`7a81ddb`](https://github.com/vpndetection-io/discord-plugin/commit/7a81ddb679641028dac90b29f4e585d0aea54e48))
- Take `ws` 8.23.4 in discord.js, which fixes two ways to stall the bot (GHSA-8862-65x6-997w and GHSA-25qv-j4h4-x525), and `vpndetection` 6.6.2 in discord.py ([`9b79c6f`](https://github.com/vpndetection-io/discord-plugin/commit/9b79c6f43899e35fe40cb6a4ef66c38c68b3ccce))

## 1.1.5 - 2026-12-31

### Fixes

- Take discord.js 14.29.0 ([`387491a`](https://github.com/vpndetection-io/discord-plugin/commit/387491a5991875ff29202870ddf18f05b3bebb29))

## 1.1.4 - 2026-12-29

### Fixes

- Take vpndetection 6.5.1, 6.6.1 on PyPI, and vpndetection-express 3.0.11, which reads a member's address where a proxy writes it with its port ([`6b64023`](https://github.com/vpndetection-io/discord-plugin/commit/6b6402395dbce3b9f07e0afd77c0481aedc951f8))

## 1.1.3 - 2026-12-28

### Fixes

- Tell the mod channel why a member was refused even when Discord won't say which roles they hold, as for one who left. The member got an error page and the channel heard nothing ([`0bfb25f`](https://github.com/vpndetection-io/discord-plugin/commit/0bfb25ff1f80ead69b5dede93bd0ccb7465cab9e))
- Never say that a link gave a role back when Discord refused it and a moderator gave it by hand ([`0bfb25f`](https://github.com/vpndetection-io/discord-plugin/commit/0bfb25ff1f80ead69b5dede93bd0ccb7465cab9e))
- Let a member in, and tell the mod channel at once, when Discord gives the role back and still answers with an error ([`8bf2f30`](https://github.com/vpndetection-io/discord-plugin/commit/8bf2f30496f7e042e622f698ce145ff771700242))

## 1.1.2 - 2026-12-28

### Fixes

- Tell your moderators when a link gives a member the role back. A role they took away within the link's 15 minutes came back on a reload with no word ([`26c04a7`](https://github.com/vpndetection-io/discord-plugin/commit/26c04a7eaa32a2133117a037414347b37f6de205)), ([`dc3f0f7`](https://github.com/vpndetection-io/discord-plugin/commit/dc3f0f75c07c00053f3bc0a23f62180fbbf2c294))
- Refuse to start on a `TRUST_PROXY` that covers the whole internet, such as `0.0.0.0/1, 128.0.0.0/1` or `2000::/3`, which let a member choose the address looked up ([`26c04a7`](https://github.com/vpndetection-io/discord-plugin/commit/26c04a7eaa32a2133117a037414347b37f6de205))
- Take `vpndetection` 6.5.0 and `vpndetection-express` 3.0.10 in discord.js, and `vpndetection` 6.6.0 in discord.py ([`f0d7838`](https://github.com/vpndetection-io/discord-plugin/commit/f0d7838728a692a4a2d6443404e57a61a919c466))

## 1.1.1 - 2026-12-27

### Fixes

- Check members whose address your proxy writes with a port, as Azure's Application Gateway does. Each of them was verified unchecked ([`6927e00`](https://github.com/vpndetection-io/discord-plugin/commit/6927e001ea4c1c2a58d194abc53579d4aef4f418)), ([`c54b8f7`](https://github.com/vpndetection-io/discord-plugin/commit/c54b8f7589dfe4c9faa9309060a4e778675c40e1))
- Tell your moderators when `phoneproxy` went unchecked, because the answer doesn't say which networks are phones' ([`6927e00`](https://github.com/vpndetection-io/discord-plugin/commit/6927e001ea4c1c2a58d194abc53579d4aef4f418)), ([`c54b8f7`](https://github.com/vpndetection-io/discord-plugin/commit/c54b8f7589dfe4c9faa9309060a4e778675c40e1))
- Take `vpndetection` 6.4.2 and `vpndetection-express` 3.0.9 in discord.js, and `vpndetection` 6.5.1 in discord.py, which know more crawlers and log a wrong API address ([`2291523`](https://github.com/vpndetection-io/discord-plugin/commit/22915238b7fabbc8d0dd75c6964fd9e8b297f686))

## 1.1.0 - 2026-12-26

### Features

- Verify members on a phone network where one phone with a proxy app marks the address they all share. `proxy` no longer refuses a residential or mobile proxy there, and that includes proxies that really run on somebody's phone. Your moderators read which it was, and adding `phoneproxy` to `VPNDETECTION_REFUSE` refuses them again ([`647d0dc`](https://github.com/vpndetection-io/discord-plugin/commit/647d0dc2da3e6b6b89cc64ed0ba82c019f74126b)), ([`8f073af`](https://github.com/vpndetection-io/discord-plugin/commit/8f073af09e05b530311b278cd0e0fbc2b2398819))

### Fixes

- Take vpndetection 6.4.1 and vpndetection-express 3.0.8 in discord.js, which know eight more crawlers ([`84f396f`](https://github.com/vpndetection-io/discord-plugin/commit/84f396f7ba6561cbfe0cc94ef7fe242a65059939))

## 1.0.8 - 2026-12-25

### Fixes

- Take `vpndetection` 6.4.0 and `vpndetection-express` 3.0.7 for discord.js, and `vpndetection` 6.5.0 for discord.py: text that is no IP address is refused before anything is sent ([`3bb7b02`](https://github.com/vpndetection-io/discord-plugin/commit/3bb7b0211642163c7a1d470bb83825a712832709))

## 1.0.7 - 2026-12-24

### Fixes

- discord.py: trust a proxy that `TRUST_PROXY` names as `::ffff:10.0.0.5`. Every member was looked up as the proxy instead ([`a46e3c5`](https://github.com/vpndetection-io/discord-plugin/commit/a46e3c5df4e78482be0fee8863dd658909246cb6))

## 1.0.6 - 2026-12-24

### Fixes

- discord.py: start. Every start stopped with `'flag_value' object has no attribute 'value'` ([`eaf2306`](https://github.com/vpndetection-io/discord-plugin/commit/eaf2306db6fcb4370930654a04e17f0b9bb23f41))
- Give the role to a member who left, rejoined and opened the same link again: they read "You're verified" and stayed locked out ([`ed06566`](https://github.com/vpndetection-io/discord-plugin/commit/ed0656638af1c5cf6a60009c45853fbce5fe9208))
- Judge a privacy relay as a relay alone: people on iCloud Private Relay were refused as a proxy, or as hosting, though relays are allowed ([`ed06566`](https://github.com/vpndetection-io/discord-plugin/commit/ed0656638af1c5cf6a60009c45853fbce5fe9208))
- Name in the moderators' note what your key's answer left unchecked ([`ed06566`](https://github.com/vpndetection-io/discord-plugin/commit/ed0656638af1c5cf6a60009c45853fbce5fe9208))
- Send the moderators' note again when Discord didn't take it ([`ed06566`](https://github.com/vpndetection-io/discord-plugin/commit/ed0656638af1c5cf6a60009c45853fbce5fe9208)), ([`eaf2306`](https://github.com/vpndetection-io/discord-plugin/commit/eaf2306db6fcb4370930654a04e17f0b9bb23f41))
- Refuse VPNs, Tor and proxies when `VPNDETECTION_REFUSE` is blank, which used to refuse nobody ([`eaf2306`](https://github.com/vpndetection-io/discord-plugin/commit/eaf2306db6fcb4370930654a04e17f0b9bb23f41))
- discord.py: take a `TRUST_PROXY` range such as `172.17.0.1/16`, and read a proxy's `::ffff:` address as the IPv4 one it is ([`eaf2306`](https://github.com/vpndetection-io/discord-plugin/commit/eaf2306db6fcb4370930654a04e17f0b9bb23f41))
- discord.py: refuse a link the Node.js version signed, which never ran out ([`eaf2306`](https://github.com/vpndetection-io/discord-plugin/commit/eaf2306db6fcb4370930654a04e17f0b9bb23f41))
- Build with `vpndetection` 6.3.0 and 6.4.0, and `vpndetection-express` 3.0.6 ([`ed06566`](https://github.com/vpndetection-io/discord-plugin/commit/ed0656638af1c5cf6a60009c45853fbce5fe9208))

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
