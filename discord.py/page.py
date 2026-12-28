"""The verification page. Discord never shows a bot a member's address, so the member opens this page,
which sees it, looks it up, and has the bot grant the role or withhold it."""

import asyncio

from aiohttp import web

from verify import LINK_TTL_S, client_address, judge, read_link, restore, settle

REFUSED_LINK = "This link has expired or isn't yours. Ask the bot for a new one."


def create_app(settings, http, lookups):
    # What each link last came to, and the settling of it, so that reloading one doesn't flood the mod channel and two
    # opens at once don't lose its message.
    settled = {}

    def forget(link, entry):
        if settled.get(link) is entry:
            del settled[link]

    # A message of a role given back that Discord didn't take is owed to the next open.
    async def give_back(entry, user_id, verdict):
        entry["owed"] = not await restore(http, settings, user_id, verdict, entry["owed"])

    async def settle_link(link, user_id, verdict):
        before = settled.get(link)
        # Shielded: a member who closes the page has still been verified.
        if before is not None and before["note"] == verdict["note"]:
            if not await asyncio.shield(before["done"]):
                # Discord didn't take that open's message, so the first open to get here sends it, and any other
                # waits on it.
                forget(link, before)
                await settle_link(link, user_id, verdict)
            elif not verdict["refuse"]:
                # Opens at once share one look at the member, so a lost role is told once.
                if before["restoring"] is None or before["restoring"].done():
                    before["restoring"] = asyncio.ensure_future(give_back(before, user_id, verdict))
                await asyncio.shield(before["restoring"])
            return
        done = asyncio.ensure_future(settle(http, settings, user_id, verdict))
        entry = {"note": verdict["note"], "done": done, "restoring": None, "owed": False}
        settled[link] = entry
        asyncio.get_running_loop().call_later(LINK_TTL_S, forget, link, entry)

        # A message Discord didn't take is sent again at the next open, and a role it refused is asked for again.
        def forget_unless_told(task):
            if task.cancelled() or task.exception() is not None or not task.result():
                forget(link, entry)

        done.add_done_callback(forget_unless_told)
        await asyncio.shield(done)

    async def verify(request):
        user_id = read_link(settings["secret"], request.query)
        if user_id is None:
            return page(REFUSED_LINK, 403)
        # A proxy may add a line of its own beside the one a member sent, so every line is read, in order.
        forwarded = ", ".join(request.headers.getall("X-Forwarded-For", []))
        ip = client_address(request.remote, forwarded, settings["trust_proxy"])
        result, error = None, None
        if ip is not None:
            try:
                result = await lookups.lookup(ip)
            except Exception as err:  # A lookup never locks a member out: judge says it went unchecked.
                error = err
        verdict = judge(settings, result, error)
        try:
            await settle_link(request.query["s"], user_id, verdict)
        except Exception as err:
            print(f"couldn't settle {user_id}: {err}")
            return page("Discord didn't take the change. Try your link again in a minute.", 502)
        if verdict["refuse"]:
            return page(verdict["member"], 403)
        return page("You're verified. You can close this page and go back to Discord.", 200)

    app = web.Application()
    app.router.add_get("/verify", verify)
    return app


def page(message, status):
    body = (
        '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<title>Verification</title><p style="font:18px system-ui;max-width:32em;margin:4em auto">{message}</p>'
    )
    return web.Response(text=body, status=status, content_type="text/html")
