import express from 'express';
import { vpndetection } from 'vpndetection-express';
import { judge, LINK_TTL_MS, readLink, restore, settle, withoutPort } from './verify.js';

// Addresses far apart in IPv4 and in IPv6, which only ranges of the whole internet hold together.
const FAR_APART = [['8.8.8.8', '203.0.113.1'], ['2001:4860::1', '2600::1', '2a00::1']];

// The verification page. Discord never shows a bot a member's address, so the member opens this page,
// which sees it, looks it up, and has the bot grant the role or withhold it.
export function createApp({ settings, rest, client }) {
    const app = express();
    // Only the proxies settings.trustProxy names may say where a member connects from, through
    // X-Forwarded-For: a member's own copy of that header is never read.
    app.set('trust proxy', settings.trustProxy ?? 'loopback');
    // Express refuses 0.0.0.0/0, and takes its two halves or ::ffff:0.0.0.0/96, the same in IPv6's spelling.
    const trusts = app.get('trust proxy fn');
    if (FAR_APART.some((addresses) => addresses.every((address) => trusts(address, 0)))) {
        throw new Error('TRUST_PROXY is every address, so a member could choose the one looked up');
    }
    app.use((req, res, next) => {
        const forwarded = req.headers['x-forwarded-for'];
        if (forwarded) req.headers['x-forwarded-for'] = forwarded.split(',').map(withoutPort).join(', ');
        next();
    });

    // What each link last came to, and the settling of it, so that reloading one doesn't flood the mod channel and two
    // opens at once don't lose its message.
    const settled = new Map();
    const forget = (link, entry) => {
        if (settled.get(link) === entry) settled.delete(link);
    };
    // A message of a role given back that Discord didn't take is owed to the next open.
    const giveBack = async (entry, userId, verdict) => {
        entry.owed = !await restore(rest, settings, userId, verdict, entry.owed);
    };
    const settleLink = async (link, userId, verdict) => {
        const before = settled.get(link);
        if (before?.note === verdict.note) {
            if (!await before.done) {
                // Discord didn't take that open's message, so the first open to get here sends it, and any other
                // waits on it.
                forget(link, before);
                await settleLink(link, userId, verdict);
            } else if (!verdict.refuse) {
                // Opens at once share one look at the member, so a lost role is told once.
                before.restoring ??= giveBack(before, userId, verdict).finally(() => { before.restoring = undefined; });
                await before.restoring;
            }
            return;
        }
        const entry = { note: verdict.note, done: settle(rest, settings, userId, verdict), owed: false };
        settled.set(link, entry);
        setTimeout(() => forget(link, entry), LINK_TTL_MS).unref();
        // A message Discord didn't take is sent again at the next open, and a role it refused is asked for again.
        entry.done.then((told) => told || forget(link, entry), () => forget(link, entry));
        await entry.done;
    };

    const check = vpndetection({ client });
    app.get('/verify', (req, res, next) => {
        const userId = readLink(settings.secret, req.query);
        if (!userId) {
            res.status(403).type('html').send(page('This link has expired or isn\'t yours. Ask the bot for a new one.'));
            return;
        }
        req.memberId = userId;
        next();
    }, check, async (req, res) => {
        const verdict = judge(settings, req.vpndetection);
        try {
            await settleLink(req.query.s, req.memberId, verdict);
            res.status(verdict.refuse ? 403 : 200).type('html').send(page(verdict.member
                ?? 'You\'re verified. You can close this page and go back to Discord.'));
        } catch (err) {
            console.error(`couldn't settle ${req.memberId}: ${err.message}`);
            res.status(502).type('html').send(page('Discord didn\'t take the change. Try your link again in a minute.'));
        }
    });
    return app;
}

function page(message) {
    return `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">`
        + `<title>Verification</title><p style="font:18px system-ui;max-width:32em;margin:4em auto">${message}</p>`;
}
