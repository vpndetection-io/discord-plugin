import express from 'express';
import { vpndetection } from 'vpndetection-express';
import { grant, holdsRole, judge, LINK_TTL_MS, readLink, tell, withoutPort } from './verify.js';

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

    // What each link came to, so that reloading one doesn't flood the mod channel, with its roles in one line and its
    // messages in another. A member waits for the role alone: Discord can hold up a message about an earlier open.
    const links = new Map();
    const settleLink = (link, userId, verdict) => {
        let state = links.get(link);
        if (!state) {
            state = { roles: Promise.resolve(), messages: Promise.resolve() };
            links.set(link, state);
            setTimeout(() => links.delete(link), LINK_TTL_MS).unref();
        }
        const role = state.roles.then(() => giveRole(state, userId, verdict));
        state.roles = role.catch(() => {});
        state.messages = state.messages.then(async () => {
            // A role Discord refused is no verdict to tell, and the member is asked to try again.
            const told = await role.then((isBack) => ({ isBack, note: verdict.note }), () => ({}));
            await report(state, userId, told);
        });
        return role;
    };
    // Gives the role to a member who isn't refused. Answers whether it's given back: they had it by this link and lost it.
    const giveRole = async (state, userId, verdict) => {
        if (verdict.refuse) {
            state.given = undefined;
            return false;
        }
        if (state.given !== verdict.note) {
            await grant(rest, settings, userId, verdict.note);
            state.given = verdict.note;
            return false;
        }
        if (await holdsRole(rest, settings, userId)) return false;
        const failed = await grant(rest, settings, userId, verdict.note).then(() => undefined, (err) => err);
        // Discord may give the role and still answer with an error, so then the member is asked after.
        if (failed && !await holdsRole(rest, settings, userId).catch(() => false)) throw failed;
        return true;
    };
    // Tells the mod channel what it doesn't know yet. A message Discord didn't take is sent again at the next open.
    const report = async (state, userId, { isBack, note }) => {
        // Where the channel never heard of the role, the plain note below says it all.
        if (isBack && state.told === note) state.owed = `${note} again by the same link: they had lost the role`;
        if (state.owed !== undefined && await tell(rest, settings, userId, state.owed)) state.owed = undefined;
        if (note !== undefined && state.told !== note) {
            state.told = await tell(rest, settings, userId, note) ? note : undefined;
        }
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
