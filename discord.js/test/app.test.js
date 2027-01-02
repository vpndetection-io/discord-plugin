import assert from 'node:assert/strict';
import { createServer, get } from 'node:http';
import { after, before, beforeEach, test } from 'node:test';
import { REST } from 'discord.js';
import { VPNDetection } from 'vpndetection';
import { createApp } from '../src/app.js';
import { decide, makeLink, namedFetch, readSettings, VERSION, withoutPort } from '../src/verify.js';

const MEMBER = '123456789012345678';
const settings = {
    guildId: '111111111111111111', roleId: '222222222222222222', modChannelId: '333333333333333333',
    secret: 'test-secret', publicUrl: 'http://page', refuse: ['vpn', 'tor', 'proxy'],
};

// Answers by address, as the API would, each holding every member either brand's client requires.
const BASE = {
    is_bogon: false, is_vpn: false, is_tor: false, is_relay: false, is_anycast: false, tor: {}, relay: {}, hostname: '',
    location: {
        continent: 'NA', continent_name: 'North America', country: 'US', country_name: 'United States',
        timezone: 'America/Chicago', currency_code: 'USD', currency_name: 'US Dollar', currency_symbol: '$',
        flag_emoji: '', flag_unicode: '',
    },
    asn: {
        asn: 64500, name: 'Example', domain: 'example.com', prefix: '192.0.2.0/24', country: 'US', rpki_status: 'valid',
    },
};
// What a paid plan's answer adds to a free key's.
const PAID = {
    is_hosting: false, is_resproxy: false, is_dcproxy: false, is_ispproxy: false, is_mobproxy: false, is_pubproxy: false,
    is_carrier: false,
};
const ANSWERS = {
    '45.83.91.1': { ...PAID, is_vpn: true, vpn: { provider: 'nordvpn' } },
    '185.220.101.1': { ...PAID, is_tor: true },
    '172.225.0.1': { ...PAID, is_relay: true, is_hosting: true, is_resproxy: true },
    '172.58.0.1': { ...PAID, is_carrier: true, is_mobproxy: true },
    '172.58.0.3': { ...PAID, is_carrier: undefined, is_mobproxy: true },
    '172.58.0.4': { ...PAID, is_carrier: true, is_pubproxy: true },
    '8.8.8.8': PAID,
    '73.15.1.2': {},
};

let discord;
let api;
let apiDown = false;
let roleFails = false;
// Who holds the role, as Discord keeps it, and whether it answers what a member holds.
let roles = [];
let memberFails = false;
let postFails = false;
// Set while Discord holds messages up, and called to let them through.
let release;
let held = Promise.resolve();
let calls = [];
let page;
// A link of its own for each test, since the page remembers what each came to.
let links = 0;
let link;

function listen(handler) {
    return new Promise((resolve) => {
        const server = createServer(handler);
        server.listen(0, '127.0.0.1', () => resolve(server));
    });
}

before(async () => {
    // A stand-in for Discord's REST API, recording each call.
    discord = await listen((req, res) => {
        let body = '';
        req.on('data', (chunk) => { body += chunk; });
        req.on('end', () => {
            calls.push({ method: req.method, path: req.url, body: body ? JSON.parse(body) : undefined });
            // Discord answers a role grant 204 with no body, and a message with the message.
            if (req.method === 'PUT') {
                // 'applied': Discord gives the role and still answers with an error.
                if (!roleFails || roleFails === 'applied') roles = [settings.roleId];
                res.writeHead(roleFails ? 403 : 204).end();
                roleFails = roleFails === 'once' || roleFails === 'applied' ? false : roleFails;
                return;
            }
            if (req.method === 'GET') {
                const status = memberFails ? 403 : 200;
                res.writeHead(status, { 'Content-Type': 'application/json' }).end(JSON.stringify({ roles }));
                return;
            }
            const status = postFails ? 403 : 200;
            postFails = postFails === 'once' ? false : postFails;
            held.then(() => res.writeHead(status, { 'Content-Type': 'application/json' }).end('{"id":"1"}'));
        });
    });
    api = await listen((req, res) => {
        const ip = decodeURIComponent(req.url.split('?')[0].split('/').pop());
        calls.push({ method: 'LOOKUP', ip, agent: req.headers['user-agent'] });
        if (apiDown) return void res.writeHead(500).end();
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ ...BASE, ip, ...ANSWERS[ip] }));
    });
    const rest = new REST({ api: `http://127.0.0.1:${discord.address().port}/api`, retries: 0 }).setToken('test');
    const client = new VPNDetection({
        apiKey: 'test',
        baseUrl: `http://127.0.0.1:${api.address().port}`,
        cache: false,
        fetch: namedFetch(),
    });
    page = await listen(createApp({ settings, rest, client }));
});

after(() => [discord, api, page].forEach((server) => server.close()));
beforeEach(() => {
    calls = [];
    apiDown = false;
    roleFails = false;
    memberFails = false;
    postFails = false;
    roles = [];
    link = makeLink(settings, MEMBER, Date.now() + (links += 1));
});

// The page answers before the mod channel hears of an open, so this waits until no call has come for a while.
async function open(ip, opened = link) {
    const answer = await visit(ip, opened);
    for (let seen = -1; seen !== calls.length;) {
        seen = calls.length;
        await new Promise((resolve) => { setTimeout(resolve, 60); });
    }
    return answer;
}

// Opens a link as the page's proxy passes it on: `ip` is what X-Forwarded-For holds, a line each when it is a list.
function visit(ip, opened = link) {
    const url = new URL(opened);
    const options = {
        port: page.address().port, path: url.pathname + url.search, headers: { 'X-Forwarded-For': ip },
    };
    return new Promise((resolve, reject) => {
        get(options, async (res) => {
            const chunks = await res.toArray();
            resolve({ status: res.statusCode, text: Buffer.concat(chunks).toString() });
        }).on('error', reject);
    });
}

const roleCall = () => calls.find((c) => c.method === 'PUT');
const modPath = `/api/v10/channels/${settings.modChannelId}/messages`;
const modPost = () => calls.find((c) => c.method === 'POST' && c.path === modPath);

test('a clean address gets the role, and the mod channel hears it', async () => {
    const { status, text } = await open('8.8.8.8');
    assert.equal(status, 200);
    assert.match(text, /verified/);
    assert.equal(roleCall().path, `/api/v10/guilds/${settings.guildId}/members/${MEMBER}/roles/${settings.roleId}`);
    assert.equal(modPost().body.content, `<@${MEMBER}> verified`);
    assert.deepEqual(modPost().body.allowed_mentions, { parse: [] });
    const agent = calls.find((c) => c.method === 'LOOKUP').agent;
    assert.ok(agent.startsWith(`vpndetection-discord/${VERSION} vpndetection-nodejs/`), agent);
});

test('a VPN is refused, and the mod channel names its provider but never the address', async () => {
    const { status, text } = await open('45.83.91.1');
    assert.equal(status, 403);
    assert.match(text, /a VPN/);
    assert.equal(roleCall(), undefined);
    assert.equal(modPost().body.content, `<@${MEMBER}> refused: connected through a VPN (nordvpn)`);
    assert.doesNotMatch(modPost().body.content, /45\.83/);
});

test('Tor is refused', async () => {
    assert.equal((await open('185.220.101.1')).status, 403);
    assert.equal(roleCall(), undefined);
    assert.match(modPost().body.content, /refused: connected through Tor$/);
});

test('a privacy relay is allowed, and said so', async () => {
    assert.equal((await open('172.225.0.1')).status, 200);
    assert.ok(roleCall());
    assert.match(modPost().body.content, /verified, through a privacy relay, which is allowed$/);
});

test('an address a member writes is never the one checked', async () => {
    assert.equal((await open('8.8.8.8, 45.83.91.1')).status, 403);
    assert.equal((await open(['8.8.8.8', '45.83.91.1'])).status, 403);
});

test('a private address is not checked, and the mod channel hears what to set', async () => {
    assert.equal((await open('172.17.0.1')).status, 200);
    assert.match(modPost().body.content, /verified unchecked: the page saw a private address, so set TRUST_PROXY/);
});

test('reloading a link tells Discord nothing new, until the verdict changes', async () => {
    await Promise.all([open('45.83.91.1'), open('45.83.91.1'), open('45.83.91.1')]);
    assert.equal((await open('45.83.91.1')).status, 403);
    assert.equal(calls.filter((c) => c.path === modPath).length, 1);
    assert.equal((await open('8.8.8.8')).status, 200);
    assert.equal(calls.filter((c) => c.path === modPath).length, 2);
    assert.ok(roleCall());
});

const notes = () => calls.filter((c) => c.path === modPath).map((c) => c.body.content);
const grants = () => calls.filter((c) => c.method === 'PUT').length;
const GIVEN_BACK = `<@${MEMBER}> verified again by the same link: they had lost the role`;

test('a member who lost the role gets it back from the same link, and the mod channel hears it', async () => {
    assert.equal((await open('8.8.8.8')).status, 200);
    assert.equal((await open('8.8.8.8')).status, 200);
    assert.equal(grants(), 1, 'a reload changes nothing');
    roles = [];
    assert.equal((await open('8.8.8.8')).status, 200);
    assert.equal(grants(), 2);
    assert.deepEqual(notes(), [`<@${MEMBER}> verified`, GIVEN_BACK]);
});

test('opens at once after the role was taken give it back and say so once', async () => {
    assert.equal((await open('8.8.8.8')).status, 200);
    roles = [];
    await Promise.all([open('8.8.8.8'), open('8.8.8.8'), open('8.8.8.8')]);
    assert.equal(grants(), 2);
    assert.deepEqual(notes(), [`<@${MEMBER}> verified`, GIVEN_BACK]);
});

test('the mod channel hears of a role given back, though Discord didn\'t take the first message of it', async () => {
    assert.equal((await open('8.8.8.8')).status, 200);
    roles = [];
    postFails = 'once';
    for (let i = 0; i < 3; i += 1) assert.equal((await open('8.8.8.8')).status, 200);
    assert.deepEqual(notes(), [`<@${MEMBER}> verified`, GIVEN_BACK, GIVEN_BACK]);
});

test('a role given back is told once where the channel never heard of the first', async () => {
    postFails = 'once';
    assert.equal((await open('8.8.8.8')).status, 200);
    roles = [];
    assert.equal((await open('8.8.8.8')).status, 200);
    assert.deepEqual(roles, [settings.roleId]);
    assert.deepEqual(notes(), [`<@${MEMBER}> verified`, `<@${MEMBER}> verified`]);
});

test('a role given back after Discord failed to say what the member holds is still told as given back', async () => {
    assert.equal((await open('8.8.8.8')).status, 200);
    roles = [];
    memberFails = true;
    assert.equal((await open('8.8.8.8')).status, 502);
    memberFails = false;
    assert.equal((await open('8.8.8.8')).status, 200);
    assert.deepEqual(notes(), [`<@${MEMBER}> verified`, GIVEN_BACK]);
});

test('a role given back by a call that answered with an error is still told', async () => {
    assert.equal((await open('8.8.8.8')).status, 200);
    roles = [];
    roleFails = 'applied';
    assert.equal((await open('8.8.8.8')).status, 200);
    assert.deepEqual(notes(), [`<@${MEMBER}> verified`, GIVEN_BACK]);
});

test('an untold role given back is told at the next open, whatever that one comes to', async () => {
    assert.equal((await open('8.8.8.8')).status, 200);
    roles = [];
    postFails = 'once';
    assert.equal((await open('8.8.8.8')).status, 200);
    assert.equal((await open('45.83.91.1')).status, 403);
    assert.equal((await open('45.83.91.1')).status, 403);
    const refused = `<@${MEMBER}> refused: connected through a VPN (nordvpn)`;
    assert.deepEqual(notes(), [`<@${MEMBER}> verified`, GIVEN_BACK, GIVEN_BACK, refused]);
});

test('a role Discord goes on refusing is never told as given back', async () => {
    assert.equal((await open('8.8.8.8')).status, 200);
    roles = [];
    roleFails = true;
    for (let i = 0; i < 2; i += 1) assert.equal((await open('8.8.8.8')).status, 502);
    assert.equal((await open('45.83.91.1')).status, 403);
    assert.equal(notes().filter((n) => n === GIVEN_BACK).length, 0);
});

test('a refusal is told though Discord won\'t say what the member holds', async () => {
    assert.equal((await open('8.8.8.8')).status, 200);
    roles = [];
    postFails = 'once';
    assert.equal((await open('8.8.8.8')).status, 200);
    memberFails = true;
    assert.equal((await open('45.83.91.1')).status, 403);
    assert.match(notes().at(-1), /refused: connected through a VPN/);
});

test('a role the link didn\'t give is never told as given back', async () => {
    assert.equal((await open('8.8.8.8')).status, 200);
    roles = [];
    roleFails = 'once';
    assert.equal((await open('8.8.8.8')).status, 502);
    roles = [settings.roleId];
    assert.equal((await open('8.8.8.8')).status, 200);
    assert.deepEqual(notes(), [`<@${MEMBER}> verified`]);
});

test('a TRUST_PROXY that adds up to every address stops the start', () => {
    const every = ['0.0.0.0/1, 128.0.0.0/1', 'loopback, 2000::/3', '::ffff:10.0.0.5/96'];
    for (const trustProxy of every) {
        assert.throws(() => createApp({ settings: { ...settings, trustProxy } }), /every address/, trustProxy);
    }
    createApp({ settings: { ...settings, trustProxy: 'loopback, 172.17.0.1/16, 2001:db8::1/64' } });
});

test('of two opens at once, one whose role Discord refuses never hides the other from the moderators', async () => {
    roleFails = 'once';
    const opened = await Promise.all([open('8.8.8.8'), open('8.8.8.8')]);
    assert.equal(opened.some((o) => o.status === 200), modPost() !== undefined);
    assert.equal((await open('8.8.8.8')).status, 200);
    assert.equal(calls.filter((c) => c.path === modPath).length, 1);
});

test('a message the mod channel didn\'t take is sent again at the next open', async () => {
    postFails = true;
    assert.equal((await open('8.8.8.8')).status, 200);
    postFails = false;
    for (let i = 0; i < 2; i += 1) assert.equal((await open('8.8.8.8')).status, 200);
    assert.equal(calls.filter((c) => c.path === modPath).length, 2);
});

test('a member who turned their VPN off gets the role while Discord holds up the message about their first try', async () => {
    held = new Promise((resolve) => { release = resolve; });
    try {
        assert.equal((await open('45.83.91.1')).status, 403);
        assert.equal(notes().length, 1);
        const second = await Promise.race([
            visit('8.8.8.8'), new Promise((resolve) => { setTimeout(() => resolve({ status: 'waiting' }), 2000); }),
        ]);
        assert.equal(second.status, 200);
        assert.deepEqual(roles, [settings.roleId]);
    } finally {
        release();
        held = Promise.resolve();
    }
    while (notes().length < 2) await new Promise((resolve) => { setTimeout(resolve, 10); });
    assert.equal(notes()[1], `<@${MEMBER}> verified`, 'and the moderators hear of both, in order');
});

test('a role Discord refuses to grant can be tried again', async () => {
    roleFails = true;
    assert.equal((await open('8.8.8.8')).status, 502);
    roleFails = false;
    assert.equal((await open('8.8.8.8')).status, 200);
});

test('settings take their defaults, and a port that can\'t be one stops the start', () => {
    const env = {
        DISCORD_TOKEN: 'x', GUILD_ID: '1', VERIFIED_ROLE_ID: '2', MOD_CHANNEL_ID: '3', LINK_SECRET: 's',
        PUBLIC_URL: 'http://page',
    };
    const read = readSettings({ ...env, PORT: '', VPNDETECTION_REFUSE: ' ' });
    assert.deepEqual([read.port, read.trustProxy, read.refuse], [3000, 'loopback', ['vpn', 'tor', 'proxy']]);
    assert.throws(() => readSettings({ ...env, PORT: 'http' }), /PORT is http/);
});

test('a link that is forged, someone else\'s or expired changes nothing', async () => {
    const forged = new URL(link);
    forged.searchParams.set('u', '987654321098765432');
    assert.equal((await open('8.8.8.8', forged.href)).status, 403);
    assert.equal((await open('8.8.8.8', makeLink(settings, MEMBER, Date.now() - 16 * 60 * 1000))).status, 403);
    assert.equal((await open('8.8.8.8', 'http://page/verify')).status, 403);
    assert.deepEqual(calls, []);
});

test('a failed lookup lets the member in, and tells the moderators it went unchecked', async () => {
    apiDown = true;
    assert.equal((await open('8.8.8.8')).status, 200);
    assert.ok(roleCall());
    assert.match(modPost().body.content, /verified unchecked: the lookup failed \(server_error\)$/);
});

test('a relay is refused as a relay alone, never as a proxy or hosting', async (t) => {
    t.after(() => { settings.refuse = ['vpn', 'tor', 'proxy']; });
    settings.refuse = ['proxy', 'hosting'];
    assert.equal((await open('172.225.0.1')).status, 200);
    settings.refuse = ['proxy', 'relay'];
    assert.equal((await open('172.225.0.1')).status, 403);
    assert.match(modPost().body.content, /through a privacy relay/);
});

test('a proxy on a phone network is refused as phoneproxy alone', async (t) => {
    t.after(() => { settings.refuse = ['vpn', 'tor', 'proxy']; });
    assert.equal((await open('172.58.0.1')).status, 200);
    assert.match(modPost().body.content, /verified, through a proxy on a phone network, which is allowed$/);
    assert.equal((await open('172.58.0.4')).status, 200, 'a public proxy there');
    assert.equal(decide({ isCarrier: true, isDcproxy: true }, ['proxy']).signal, 'proxy');
    assert.equal(decide({ isCarrier: true, isIspproxy: true }, ['proxy']).signal, 'proxy');
    settings.refuse = ['vpn', 'tor', 'proxy', 'phoneproxy'];
    calls = [];
    assert.equal((await open('172.58.0.1')).status, 403);
    assert.match(modPost().body.content, /refused: connected through a proxy on a phone network$/);
    assert.equal((await open('172.58.0.4')).status, 403);
});

test('the note names what the key\'s answer left unchecked', async () => {
    assert.equal((await open('73.15.1.2')).status, 200);
    assert.match(modPost().body.content, /> verified, not checked for a proxy$/);
});

test('phoneproxy goes unchecked where the answer doesn\'t say which networks are phones\'', async (t) => {
    t.after(() => { settings.refuse = ['vpn', 'tor', 'proxy']; });
    settings.refuse = ['phoneproxy'];
    assert.equal((await open('172.58.0.3')).status, 200);
    assert.match(modPost().body.content, /, not checked for a proxy on a phone network$/);
    assert.deepEqual(decide({ isResproxy: false, isMobproxy: false, isPubproxy: false }, ['phoneproxy']).unanswered, []);
});

test('an address that a proxy writes with its port is looked up without it', async () => {
    for (const written of ['45.83.91.1:52110', '[::ffff:45.83.91.1]:52110', '[::ffff:45.83.91.1]']) {
        calls = [];
        link = makeLink(settings, MEMBER, Date.now() + (links += 1));
        assert.equal((await open(written)).status, 403, written);
        assert.match(calls.find((c) => c.method === 'LOOKUP').ip, /^(::ffff:)?45\.83\.91\.1$/);
    }
    assert.equal(withoutPort('2001:db8::1'), '2001:db8::1');
    calls = [];
    link = makeLink(settings, MEMBER, Date.now() + (links += 1));
    await open('8.8.8.8, []:0');
    assert.match(modPost().body.content, /verified unchecked/, 'an entry with no address never gives way to the one before it');
});

test('every kind of proxy is a proxy', () => {
    for (const flag of ['isResproxy', 'isDcproxy', 'isIspproxy', 'isMobproxy', 'isPubproxy']) {
        assert.equal(decide({ [flag]: true }, ['proxy']).signal, 'proxy', flag);
    }
});
