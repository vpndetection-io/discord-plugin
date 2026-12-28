import { createHmac, timingSafeEqual } from 'node:crypto';
import { Routes } from 'discord.js';

// The example's own version, held to CHANGELOG.md's newest by check.sh. The User-Agent names it first.
export const VERSION = '1.1.1';
export const USER_AGENT = `vpndetection-discord/${VERSION}`;

// The two kinds a phone with a proxy app is seen as. The others are servers, on whatever network.
const PHONE_FLAGS = ['isResproxy', 'isMobproxy'];

// Each signal a server can refuse, the flags that raise it, and how a message names it.
const SIGNALS = {
    vpn: { flags: ['isVpn'], label: 'a VPN' },
    tor: { flags: ['isTor'], label: 'Tor' },
    relay: { flags: ['isRelay'], label: 'a privacy relay' },
    proxy: { flags: ['isDcproxy', 'isIspproxy', 'isPubproxy', ...PHONE_FLAGS], label: 'a proxy' },
    phoneproxy: { flags: PHONE_FLAGS, label: 'a proxy on a phone network' },
    hosting: { flags: ['isHosting'], label: 'a hosting network' },
};

// Many addresses of iCloud Private Relay and company gateways are on hosting networks or seen in proxy pools as well, so
// neither counts against a relay: `relay` alone says what becomes of its people.
const NOT_FOR_RELAYS = new Set(['hosting', 'proxy', 'phoneproxy']);

// A relay (iCloud Private Relay, a browser's built-in proxy) is a privacy feature, not a way round a ban,
// so it is allowed unless a server refuses it. So is hosting, where cloud desktops connect from.
const DEFAULT_REFUSE = ['vpn', 'tor', 'proxy'];

// A fetch for the SDK that names this example ahead of the SDK's own name, which it sets on the Request
// before this sees it.
export function namedFetch(fetchImpl = globalThis.fetch) {
    return (input, init) => {
        const request = new Request(input, init);
        request.headers.set('User-Agent', `${USER_AGENT} ${request.headers.get('User-Agent') ?? ''}`.trim());
        return fetchImpl(request);
    };
}

// How long a link works once the bot hands it out.
export const LINK_TTL_MS = 15 * 60 * 1000;

export function readSettings(env) {
    const need = (name) => {
        const value = (env[name] ?? '').trim();
        if (!value) throw new Error(`${name} is not set`);
        return value;
    };
    const named = (env.VPNDETECTION_REFUSE ?? '').split(',').map((s) => s.trim()).filter(Boolean);
    const refuse = named.length ? named : DEFAULT_REFUSE;
    const unknown = refuse.filter((s) => !(s in SIGNALS));
    if (unknown.length) {
        const known = Object.keys(SIGNALS).join(', ');
        throw new Error(`VPNDETECTION_REFUSE names ${unknown.join(', ')}; it takes ${known}`);
    }
    const port = Number(env.PORT?.trim() || 3000);
    if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error(`PORT is ${env.PORT}, not a port`);
    return {
        apiKey: (env.VPNDETECTION_API_KEY ?? '').trim(),
        token: need('DISCORD_TOKEN'),
        guildId: need('GUILD_ID'),
        roleId: need('VERIFIED_ROLE_ID'),
        modChannelId: need('MOD_CHANNEL_ID'),
        secret: need('LINK_SECRET'),
        publicUrl: need('PUBLIC_URL').replace(/\/+$/, ''),
        port,
        trustProxy: (env.TRUST_PROXY ?? '').trim() || 'loopback',
        refuse,
    };
}

// The address in one entry of X-Forwarded-For, which some proxies, Azure's Application Gateway among them, write with a
// port, and an IPv6 one in brackets.
export function withoutPort(entry) {
    return entry.trim().replace(/^\[([^\]]+)\](?::\d+)?$/, '$1').replace(/^(\d+(?:\.\d+){3}):\d+$/, '$1');
}

// A link names one member and expires, signed so that nobody verifies someone else.
export function makeLink({ publicUrl, secret }, userId, now = Date.now()) {
    const expires = now + LINK_TTL_MS;
    return `${publicUrl}/verify?u=${userId}&e=${expires}&s=${sign(secret, userId, expires)}`;
}

export function readLink(secret, query, now = Date.now()) {
    const { u, e, s } = query;
    if (typeof u !== 'string' || typeof e !== 'string' || typeof s !== 'string') return undefined;
    if (!/^\d{17,20}$/.test(u) || !/^\d+$/.test(e) || Number(e) < now) return undefined;
    const want = Buffer.from(sign(secret, u, e));
    const got = Buffer.from(s);
    return want.length === got.length && timingSafeEqual(want, got) ? u : undefined;
}

function sign(secret, userId, expires) {
    return createHmac('sha256', secret).update(`${userId}.${expires}`).digest('base64url');
}

function counts(signal, result) {
    return !(result.isRelay && NOT_FOR_RELAYS.has(signal));
}

// A phone network puts thousands of people behind one address, and one phone with a proxy app marks it for all of
// them, so there `proxy` leaves the two kinds a phone can be to `phoneproxy`.
function raises(signal, result) {
    if (!counts(signal, result) || (signal === 'phoneproxy' && !result.isCarrier)) return false;
    const elsewhere = signal === 'proxy' && result.isCarrier ? PHONE_FLAGS : [];
    return SIGNALS[signal].flags.some((flag) => result[flag] === true && !elsewhere.includes(flag));
}

// Whether the answer can't speak for a signal. A phone's proxy needs to know the phone networks too, unless no such
// proxy was seen.
function unknown(signal, result) {
    const { flags } = SIGNALS[signal];
    return flags.every((flag) => result[flag] === undefined)
        || (signal === 'phoneproxy' && result.isCarrier === undefined && flags.some((flag) => result[flag] !== false));
}

// The first refused signal the answer raises, else the refused ones it can't speak for: a flag the key
// doesn't answer is unknown, never clean, and refuses nothing.
export function decide(result, refuse) {
    const raised = (signal) => raises(signal, result);
    const refused = refuse.find(raised);
    const allowed = Object.keys(SIGNALS).filter((s) => !refuse.includes(s) && raised(s));
    const unanswered = refuse.filter((s) => counts(s, result) && unknown(s, result));
    return refused
        ? { refuse: true, signal: refused, label: SIGNALS[refused].label }
        : { refuse: false, allowed, unanswered };
}

// What one visit to the page comes to: whether the member is refused, what a refused one reads, and the note the
// moderators get. A lookup that didn't run verifies the member, and the note says so.
export function judge(settings, lookup) {
    const { result, error } = lookup ?? {};
    if (!result) {
        return { refuse: false, note: `verified unchecked: the lookup failed (${error?.kind ?? 'no address'})` };
    }
    // The address of a proxy TRUST_PROXY doesn't name, never a member's: it would pass every check.
    if (result.isBogon) {
        const note = 'verified unchecked: the page saw a private address, so set TRUST_PROXY to your proxy';
        return { refuse: false, note };
    }
    const verdict = decide(result, settings.refuse);
    if (verdict.refuse) {
        const provider = verdict.signal === 'vpn' && result.vpn?.provider ? ` (${result.vpn.provider})` : '';
        return {
            refuse: true,
            member: `You're connected through ${verdict.label}. Turn it off, then open your link again.`,
            note: `refused: connected through ${verdict.label}${provider}`,
        };
    }
    const named = (signals, word) => signals.map((signal) => SIGNALS[signal].label).join(` ${word} `);
    const through = verdict.allowed.length ? `, through ${named(verdict.allowed, 'and')}, which is allowed` : '';
    const unchecked = verdict.unanswered.length ? `, not checked for ${named(verdict.unanswered, 'or')}` : '';
    return { refuse: false, note: `verified${through}${unchecked}` };
}

// Grants the role or withholds it, and tells the mod channel either way.
// Answers whether the channel knows. The address itself is never posted: moderators see the verdict and the
// provider, not where the member is.
export async function settle(rest, settings, userId, { refuse, note }) {
    if (!refuse) {
        await rest.put(Routes.guildMemberRole(settings.guildId, userId, settings.roleId), {
            reason: `${USER_AGENT}: ${note}`,
        });
    }
    return rest.post(Routes.channelMessages(settings.modChannelId), {
        body: { content: `<@${userId}> ${note}`, allowed_mentions: { parse: [] } },
    }).then(() => true, (err) => {
        console.error(`couldn't post to the mod channel: ${err.message}`);
        return false;
    });
}

// A link opened again after it verified the member. One who left and rejoined has lost the role and gets it back, and so
// does one a moderator took it from, so the mod channel hears of it. Answers whether it did, or had nothing to hear.
// `owed` is a message of an earlier open that Discord didn't take.
export async function restore(rest, settings, userId, { note }, owed = false) {
    const member = await rest.get(Routes.guildMember(settings.guildId, userId));
    return (!owed && member.roles.includes(settings.roleId))
        || settle(rest, settings, userId, { refuse: false, note: `${note} again by the same link: they had lost the role` });
}
