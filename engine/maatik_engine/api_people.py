"""The engine API's routes for people: users, invites, the login check, activity and work
statistics. Moved out of modal_app.py as is (16.12.2026); modal_app.api() calls register() with
the helpers they share with the other routes (the volume, who is asking, the activity log)."""

from fastapi import HTTPException, Request

import json

from maatik_engine import activity as act
from maatik_engine import users as usr


def _training(text: str) -> dict | None:
    """What the statistics need of a model version's metrics.json (without its long log)."""
    met = json.loads(text)
    return {k: v for k, v in met.items() if k != "training"} if isinstance(met, dict) else None


def register(web, *, DATA, ACTIVITY, SLUG_RE, volume, fresh, actor, log, require_admin,
             load_users, save_users, read_json, write_json, kept, save_kept) -> None:
    _read_json, _write_json = read_json, write_json
    @web.get("/v1/users")
    def list_users():
        fresh()
        return [usr.public(u) for u in load_users().values()]

    @web.get("/v1/users/{username}")
    def get_user(username: str):
        fresh()
        u = load_users().get(username)
        if not u:
            raise HTTPException(status_code=404, detail="no such user")
        return usr.public(u)

    @web.post("/v1/users")
    async def create_user(request: Request):
        """Create a user. The very first user is created by the website's setup page
        (which checks the site password) and is always an admin."""
        body = await request.json()
        fresh(0)
        users = load_users()
        first = not users
        by = None if first else require_admin(request, users)
        role = "admin" if first else body.get("role", "editor")
        problem = usr.validate_new(body.get("username", ""), body.get("display_name", ""),
                                   body.get("password", ""), role)
        if problem:
            raise HTTPException(status_code=422, detail=problem)
        if body["username"] in users:
            raise HTTPException(status_code=409, detail="שם המשתמש תפוס")
        users[body["username"]] = usr.new_user(body["username"], body["display_name"], body["password"], role, by)
        save_users(users)
        volume.commit()
        return usr.public(users[body["username"]])

    INVITES = DATA / "invites.json"

    @web.get("/v1/invites")
    def list_invites(request: Request):
        """Invite links (admin): open, used, revoked or expired. Never the secrets."""
        from maatik_engine import invites

        fresh(0)
        require_admin(request, load_users())
        return [invites.public(i) for i in _read_json(INVITES, [])][::-1]

    @web.post("/v1/invites")
    async def create_invite(request: Request):
        """A new invite link (admin). The secret is returned once and only its hash is kept."""
        from maatik_engine import invites

        body = await request.json()
        fresh(0)
        who = require_admin(request, load_users())
        try:
            token, inv = invites.new_invite(body.get("role", "editor"), who, int(body.get("days", 7)), str(body.get("note", "")))
        except (ValueError, TypeError) as e:
            raise HTTPException(status_code=422, detail=str(e))
        all_inv = _read_json(INVITES, [])
        all_inv.append(inv)
        _write_json(INVITES, all_inv[-200:])
        log(request, "invite_create", role=inv["role"])
        volume.commit()
        return {"token": token, "invite": invites.public(inv)}

    @web.delete("/v1/invites/{invite_id}")
    def revoke_invite(invite_id: str, request: Request):
        from maatik_engine import invites

        fresh(0)
        require_admin(request, load_users())
        all_inv = _read_json(INVITES, [])
        inv = next((i for i in all_inv if i["id"] == invite_id), None)
        if not inv:
            raise HTTPException(status_code=404, detail="אין הזמנה כזו")
        inv["revoked"] = True
        _write_json(INVITES, all_inv)
        volume.commit()
        return invites.public(inv)

    @web.post("/v1/invites/check")
    async def check_invite(request: Request):
        """For the website's sign-up page: is this link still good, and for which role."""
        from maatik_engine import invites

        body = await request.json()
        fresh(0)
        inv = invites.find(_read_json(INVITES, []), body.get("token", ""))
        st = invites.state(inv) if inv else "unknown"
        if st != "open":
            raise HTTPException(status_code=410, detail=st)
        return {"role": inv["role"], "expires_at": inv["expires_at"], "note": inv["note"]}

    @web.post("/v1/invites/redeem")
    async def redeem_invite(request: Request):
        """Sign up with an invite link: makes the user with the invite's role, and uses the link up."""
        from maatik_engine import invites

        body = await request.json()
        fresh(0)
        all_inv = _read_json(INVITES, [])
        inv = invites.find(all_inv, body.get("token", ""))
        if not inv or invites.state(inv) != "open":
            raise HTTPException(status_code=410, detail="הקישור כבר לא בתוקף. בקש קישור חדש.")
        users = load_users()
        username = str(body.get("username", "")).strip().lower()
        problem = usr.validate_new(username, body.get("display_name", ""), body.get("password", ""), inv["role"])
        if problem:
            raise HTTPException(status_code=422, detail=problem)
        if username in users:
            raise HTTPException(status_code=409, detail="שם המשתמש תפוס. בחר שם אחר.")
        users[username] = usr.new_user(username, body["display_name"], body["password"], inv["role"], f"invite:{inv['created_by']}")
        inv["used_by"], inv["used_at"] = username, usr.now_iso()
        save_users(users)
        _write_json(INVITES, all_inv)
        log(None, "invite_used", user=username, role=inv["role"])
        volume.commit()
        return usr.public(users[username])

    @web.put("/v1/users/{username}")
    async def update_user(username: str, request: Request):
        """An admin changes anything; a user may change their own name and password."""
        body = await request.json()
        fresh(0)
        users = load_users()
        if username not in users:
            raise HTTPException(status_code=404, detail="no such user")
        me = actor(request)
        is_admin = bool(me and users.get(me, {}).get("role") == "admin")
        if not is_admin and me != username:
            raise HTTPException(status_code=403, detail="אפשר לשנות רק את הפרטים שלך")
        u = users[username]
        if "display_name" in body:
            name = str(body["display_name"]).strip()
            if not (1 <= len(name) <= 60):
                raise HTTPException(status_code=422, detail="שם לתצוגה: 1 עד 60 תווים")
            u["display_name"] = name
        if "password" in body:
            pw = usr.clean_password(str(body["password"]))
            if len(pw) < usr.MIN_PASSWORD:
                raise HTTPException(status_code=422, detail=f"סיסמה: לפחות {usr.MIN_PASSWORD} תווים")
            u["password_hash"] = usr.hash_password(pw)
            u["password_changed_at"] = usr.now_iso()
        for key in ("role", "disabled"):
            if key in body:
                if not is_admin:
                    raise HTTPException(status_code=403, detail="רק מנהל יכול לשנות תפקיד או חסימה")
                if key == "role" and body["role"] not in usr.ROLES:
                    raise HTTPException(status_code=422, detail="תפקיד לא מוכר")
                u[key] = bool(body[key]) if key == "disabled" else body[key]
        admins = [x for x in users.values() if x["role"] == "admin" and not x.get("disabled")]
        if not admins:
            raise HTTPException(status_code=422, detail="חייב להישאר לפחות מנהל אחד פעיל")
        save_users(users)
        volume.commit()
        return usr.public(u)

    @web.post("/v1/auth/verify")
    async def verify(request: Request):
        body = await request.json()
        fresh()
        u = load_users().get(str(body.get("username", "")).strip().lower())
        ok = bool(u and not u.get("disabled")
                  and usr.check_password(usr.clean_password(str(body.get("password", ""))), u["password_hash"]))
        if not ok:
            raise HTTPException(status_code=401, detail="שם המשתמש או הסיסמה לא נכונים")
        log(None, "login", user=u["username"], commit=True)
        return usr.public(u)

    @web.post("/v1/activity")
    async def post_activity(request: Request):
        """The editor reports a minute of real work (kind "active")."""
        body = await request.json()
        if body.get("kind") != "active" or not actor(request):
            raise HTTPException(status_code=422, detail="only kind=active, with a user")
        slug = body.get("slug") if isinstance(body.get("slug"), str) and SLUG_RE.match(body["slug"]) else None
        page = body.get("page") if isinstance(body.get("page"), int) else None
        log(request, "active", slug=slug, page=page, commit=True)
        return {"ok": True}

    @web.get("/v1/stats")
    def stats(request: Request, days: int = 30):
        """Work statistics per user. An admin sees everyone; anyone else only themselves."""
        if not (1 <= days <= 366):
            raise HTTPException(status_code=400, detail="days 1..366")
        fresh()
        users = load_users()
        me = actor(request)
        trainings = []
        files = sorted((DATA / "manuscripts").glob("*/models/v*/metrics.json"))
        for m, met in zip(files, kept.read(files, _training)):
            if met and met.get("started_by"):
                trainings.append(dict(met, slug=m.parents[2].name))
        out = act.summarize(act.read(ACTIVITY, act.since_days(days), kept), trainings)
        save_kept()
        seen = {s["user"] for s in out["users"]}
        out["users"] += [act.empty_stats(n) for n in users if n not in seen]
        for s in out["users"]:
            u = users.get(s["user"], {})
            s["display_name"] = u.get("display_name", s["user"])
            s["role"] = u.get("role")
        if not (me and users.get(me, {}).get("role") == "admin"):
            out["users"] = [s for s in out["users"] if s["user"] == me]
        out["days"] = days
        return out
