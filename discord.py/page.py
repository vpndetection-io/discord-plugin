"""The verification page. Discord never shows a bot a member's address, so the member opens this page,
which sees it, looks it up, and has the bot grant the role or withhold it."""

import asyncio

from aiohttp import web

from verify import LINK_TTL_S, client_address, grant, holds_role, judge, read_link, tell

REFUSED_LINK = "This link has expired or isn't yours. Ask the bot for a new one."


def create_app(settings, http, lookups):
    # What each link came to, so that reloading one doesn't flood the mod channel, with a lock for its roles and another
    # for its messages. A member waits for the role alone: Discord can hold up a message about an earlier open.
    links = {}
    reports = set()

    async def settle_link(link, user_id, verdict):
        state = links.get(link)
        if state is None:
            state = links[link] = {
                "roles": asyncio.Lock(), "messages": asyncio.Lock(), "given": None, "told": None, "owed": None,
            }
            asyncio.get_running_loop().call_later(LINK_TTL_S, links.pop, link, None)
        # A role Discord refused is no verdict to tell, and the member is asked to try again.
        is_back, note = False, None
        async with state["roles"]:
            try:
                is_back = await give_role(state, user_id, verdict)
                note = verdict["note"]
            finally:
                # Begun in turn, and a lock is taken in turn, so the messages keep the order of the opens.
                task = asyncio.create_task(report(state, user_id, is_back, note))
                reports.add(task)
                task.add_done_callback(reports.discard)

    async def holds_if_known(user_id):
        try:
            return await holds_role(http, settings, user_id)
        except Exception:
            return False

    async def give_role(state, user_id, verdict):
        """Gives the role to a member who isn't refused. Answers whether it's given back: they had it by this link and
        lost it."""
        if verdict["refuse"]:
            state["given"] = None
            return False
        if state["given"] != verdict["note"]:
            await grant(http, settings, user_id, verdict["note"])
            state["given"] = verdict["note"]
            return False
        if await holds_role(http, settings, user_id):
            return False
        try:
            await grant(http, settings, user_id, verdict["note"])
        except Exception:
            # Discord may give the role and still answer with an error, so then the member is asked after.
            if not await holds_if_known(user_id):
                raise
        return True

    async def report(state, user_id, is_back, note):
        """Tells the mod channel what it doesn't know yet. A message it didn't take is sent again at the next open."""
        async with state["messages"]:
            # Where the channel never heard of the role, the plain note below says it all.
            if is_back and state["told"] == note:
                state["owed"] = f"{note} again by the same link: they had lost the role"
            if state["owed"] is not None and await tell(http, settings, user_id, state["owed"]):
                state["owed"] = None
            if note is not None and state["told"] != note:
                state["told"] = note if await tell(http, settings, user_id, note) else None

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
            # Shielded: a member who closes the page has still been verified.
            await asyncio.shield(settle_link(request.query["s"], user_id, verdict))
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
