# [<img src="https://s3.vpndetection.io/vpndetection-public/brand/mark.svg" alt="VPNDetection" height="28"/>](https://vpndetection.io/?utm_source=readme&utm_medium=referral&utm_campaign=discord-plugin) VPNDetection for Discord

[![license](https://img.shields.io/github/license/vpndetection-io/discord-plugin)](LICENSE)

Give a [Discord](https://discord.com) role only to members whose connection hides nothing: a Verify button, a page that checks the address, and a note to your moderators. You run it yourself, in the version you like better, discord.js or discord.py. It's built on the [VPNDetection](https://vpndetection.io/?utm_source=readme&utm_medium=referral&utm_campaign=discord-plugin) API.

## Getting Started

This is for a server that wants its own bot, or its own rules in code. If you'd rather run nothing, [our Discord app](https://docs.vpndetection.io/integrations/discord-app?utm_source=readme&utm_medium=referral&utm_campaign=discord-plugin) does the same job for any server that adds it.

A bot can't do this alone, because Discord never shows it anybody's address. So yours hands each member a link of their own, and the page behind that link sees where they connect from.

First make the bot: a new application in the [Discord Developer Portal](https://discord.com/developers/applications), whose token is on its **Bot** page. Invite it with the `bot` scope and the View Channels, Send Messages and Manage Roles permissions. In your server, make a role such as Verified, drag the bot's own role above it, and let only that role see the channels you want to protect. The bot also has to be in the private channel where your moderators read its notes.

Then get an API key by [signing up](https://app.vpndetection.io/auth/signup?utm_source=readme&utm_medium=referral&utm_campaign=discord-plugin) (a free key is enough to start) and take the version in the language you know. For [discord.js](discord.js) that's Node.js 22 or newer:

```console
git clone --depth 1 https://github.com/vpndetection-io/discord-plugin
cd discord-plugin/discord.js
npm install
cp .env.example .env
npm run post-button -- <channel ID>
npm start
```

And for [discord.py](discord.py), Python 3.11 or newer:

```console
git clone --depth 1 https://github.com/vpndetection-io/discord-plugin
cd discord-plugin/discord.py
pip install -r requirements.txt
cp .env.example .env
python main.py post-button <channel ID>
python main.py
```

Stop after the `cp` line and fill in `.env` ([every setting](#settings)). `post-button` is for once only: it puts the Verify button in the channel that new members can see. The last line starts the bot and the page together, and members can verify only while it runs, so leave it to systemd, Docker or whatever keeps your other programs up.

## Give the page an address

Members open the page in a browser, so it needs a public address with HTTPS, and `PUBLIC_URL` has to name it. With [Caddy](https://caddyserver.com) on the same machine, this is the whole configuration:

```text
verify.example.com {
    reverse_proxy localhost:3000
}
```

The page believes `X-Forwarded-For` only from a proxy that `TRUST_PROXY` names, or a member could write any address there. One on the same machine is trusted already. If yours runs in another container or on another machine, put its address or range there. The notes tell you when a proxy on your private network is missing: `verified unchecked: the page saw a private address`.

Neither version starts on a `TRUST_PROXY` that covers the whole internet, such as `0.0.0.0/1, 128.0.0.0/1` or `2000::/3`.

The notes can't tell you about a proxy with a public address, such as a CDN. With Cloudflare's proxy in front as well, every member looks like Cloudflare and gets the role, so set that DNS record to **DNS only**.

## What a member reads, and what your moderators see

| The member comes from | Their page says | The note in the mod channel |
| --- | --- | --- |
| a home, or most phones | You're verified. You can close this page and go back to Discord. | verified |
| Proton VPN | You're connected through a VPN. Turn it off, then open your link again. | refused: connected through a VPN (protonvpn) |
| Tor | the same, about Tor | refused: connected through Tor |
| iCloud Private Relay | what the first row says | verified, through a privacy relay, which is allowed |
| anywhere, when no answer came | what the first row says | verified unchecked: the lookup failed (quota_exceeded) |

Each note starts with a mention of the member, which pings nobody. A refused member can turn the VPN off and use the same link again, for 15 minutes. After that the button gives them a new one. The name of the VPN service is there if your key answers it. Moderators never see the address itself.

In those 15 minutes, a verified member's link also gives back a role they no longer have, whether they left and rejoined or a moderator took it away. The channel then reads `verified again by the same link: they had lost the role`. If the taking was meant, take the role away again once the link has run out.

If a page says that Discord didn't take the change, the bot's role is most likely still below the one it should give.

The last row happens when a lookup takes more than 2.5 seconds, when your key is refused and when your [quota](https://docs.vpndetection.io/api/rate-limits?utm_source=readme&utm_medium=referral&utm_campaign=discord-plugin#past-your-quota) is used. A member is never locked out for it, so ask your moderators to tell you about a run of `verified unchecked`. Your gate is open for as long as it lasts.

## Choose who is refused

`VPNDETECTION_REFUSE` starts as `vpn,tor,proxy`. With a free key that comes down to VPNs and Tor, since the proxy flags take [a paid plan](https://vpndetection.io/pricing?utm_source=readme&utm_medium=referral&utm_campaign=discord-plugin) that answers them.

On a phone network thousands of people share an address, and one of them with a proxy app, or one public proxy, marks it for all. Those members would be told to turn off a proxy they don't have, so `proxy` lets a residential, mobile or public proxy on a phone network by, while a datacenter or ISP proxy is still refused. They get the role, your moderators read `verified, through a proxy on a phone network, which is allowed`, and a person can look twice. Real proxies on a phone network get in that way too. If your moderators see too many of them, refuse those as well:

```text
VPNDETECTION_REFUSE=vpn,tor,proxy,phoneproxy
```

`relay` refuses iPhone users with [iCloud Private Relay](https://docs.vpndetection.io/guides/relays?utm_source=readme&utm_medium=referral&utm_campaign=discord-plugin) and people behind a company gateway, and `hosting` refuses people on a cloud desktop. Both are off for that reason. Neither `hosting` nor the two proxy words count against a relay, even where its address is marked as one.

## What this doesn't stop

The page checks a member once, at the moment they open the link. Somebody who turns the VPN off for a minute, or opens the link on their phone, is verified and can turn it back on afterwards. So this slows down the person who returns with ten accounts, and a patient one still gets in. The notes help there, since a member who was refused twice and verified a minute later is worth a look.

## Settings

Each is a line in `.env`.

| Setting | What goes there |
| --- | --- |
| `VPNDETECTION_API_KEY` | Your key. Don't run the page without it, or some members on a VPN are verified with `not checked for a VPN` in the note. |
| `DISCORD_TOKEN` | The bot's token. |
| `GUILD_ID` | Your server's ID. |
| `VERIFIED_ROLE_ID` | The ID of the role a verified member gets. |
| `MOD_CHANNEL_ID` | The ID of the channel for the notes. |
| `PUBLIC_URL` | The page's address, such as `https://verify.example.com`. |
| `LINK_SECRET` | A long random string, for instance from `openssl rand -hex 32`. It signs the links, so nobody can make one for somebody else. |
| `PORT` | The port the page listens on. `3000` if you leave it out. |
| `TRUST_PROXY` | Your proxies' addresses and ranges, separated by commas. `loopback`, a proxy on the same machine, if you leave it out. |
| `VPNDETECTION_REFUSE` | Any of `vpn`, `tor`, `relay`, `proxy`, `phoneproxy` and `hosting`, separated by commas. |

Discord shows those IDs once you turn on Developer Mode in your user settings: right-click the server, the role or the channel.

## What it sends

When a member opens their link, the page sends the address they come from to `https://api.vpndetection.io` with your key, and names itself as `vpndetection-discord/<version>`. Who the member is stays between Discord and your own machine. Our [privacy policy](https://vpndetection.io/privacy?utm_source=readme&utm_medium=referral&utm_campaign=discord-plugin) covers the address, and support@vpndetection.io answers questions.

## Other Libraries

There are official VPNDetection client libraries available for many languages including PHP, Python, Go, Java, Ruby, and many popular frameworks such as Django, Rails, and Laravel. See our GitHub at https://github.com/vpndetection-io for more.

## About VPNDetection

VPN Detection API: Accurate anonymity detection identifying VPNs, residential proxies, hosting servers, Tor nodes, CDNs, relays and more.

[<picture><source media="(prefers-color-scheme: dark)" srcset="https://s3.vpndetection.io/vpndetection-public/brand/logo-dark.svg"><img src="https://s3.vpndetection.io/vpndetection-public/brand/logo.svg" alt="VPNDetection" height="40"/></picture>](https://vpndetection.io/?utm_source=readme&utm_medium=referral&utm_campaign=discord-plugin)

## License

This project is licensed under the [MIT License](LICENSE).
