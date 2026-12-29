"""English-only Endstone forms. Every callback rechecks identity and permission."""
from endstone.form import ActionForm, Button


def form(plugin, player, title, content, choices, *, admin=True):
    owner = plugin._who(player)
    permission = "oni_capes.admin" if admin else "oni_capes.use"
    if not player.has_permission(permission):
        return
    def submit(current, index):
        if (not plugin._running or plugin._who(current) != owner or not current.has_permission(permission) or
                type(index) is not int or not 0 <= index < len(choices)):
            return
        choices[index][1](current)
    plugin._show_form(player, ActionForm(title=title, content=content,
                               buttons=[Button(text=label) for label, action in choices], on_submit=submit))


def home(p, player):
    form(p, player, "TK Cape Administration", "Catalogue, individual access and approval queue.\nNo purchase or payment processing.", [
        ("Manage cape catalogue", lambda u: catalogue(p,u)),
        ("Players / grants / groups", lambda u: players(p,u)),
        ("Review pending submissions", lambda u: submissions(p,u)),
        ("Backend status and setup", lambda u: p._management_command(u,["web","status"])),
        ("Legacy resource-pack cleanup status", lambda u: p._management_command(u,["pack","status"])),
        ("Packet diagnostics", lambda u: p._admin_status(u))])


def catalogue(p, player, page=None):
    from . import menu_ui
    if page is None:
        menu_ui.home(p, player, mode="admin")
    else:
        menu_ui.all_capes(p, player, page=page, mode="admin")


def cape(p,player,ident,on_back=None):
    c=p.capes.get(ident)
    if c is None: return
    back = on_back or (lambda u: catalogue(p,u))
    def update(u,changes):
        p._manage(u,"cape_update",{"id":ident,"changes":changes})
        cape(p,u,ident,on_back=back)
    form(p,player,c.name,f"{ident}\n{c.description}\nAccess groups: {', '.join(c.groups) or 'none'}\nPermission: {c.permission or 'none'}\nHidden only affects discovery, not entitlement.",[
        ("Make public / clear group and permission gates",lambda u:update(u,{"access":"public","permission":"","groups":[]})),
        ("Make restricted / keep existing grants and groups",lambda u:update(u,{"access":"restricted"})),
        ("Disable cape" if c.enabled else "Enable cape",lambda u:update(u,{"enabled":not c.enabled})),
        ("Hide from full catalogue" if c.visible else "Show in full catalogue",lambda u:update(u,{"visible":not c.visible})),
        ("Choose access groups",lambda u:cape_groups(p,u,ident,on_back=back)),
        ("Grant / revoke a player",lambda u:players(p,u,cape_id=ident)),
        ("Back to catalogue",back)])


def cape_groups(p,player,ident,on_back=None):
    c=p.capes.get(ident)
    if c is None:return
    choices=[]
    from .access_profile import BASE_GROUP, base_ids
    state = p.manager.snapshot(True)
    allowed_base = ident in base_ids(p.manager.data, state)
    for gid,g in state["groups"].items():
        if gid == BASE_GROUP and not allowed_base: continue
        def toggle(u,key=gid):
            live=p.capes.get(ident)
            if live is None:return
            groups=set(live.groups)
            if key in groups:groups.remove(key)
            else:groups.add(key)
            p._manage(u,"cape_update",{"id":ident,"changes":{"access":"restricted","groups":sorted(groups)}})
            cape_groups(p,u,ident,on_back=on_back)
        choices.append((f"{'[ON]' if gid in c.groups else '[OFF]'} {g['name']}",toggle))
    choices.append(("Back",lambda u:cape(p,u,ident,on_back=on_back)))
    form(p,player,"Cape access groups","Players have base access by default. Other groups require staff approval.",choices)


def players(p,player,page=0,cape_id=None):
    rows=sorted(p.manager.snapshot(True)["players"].items(),key=lambda x:x[1]["name"].casefold())
    pages=max(1,(len(rows)+9)//10);page=max(0,min(page,pages-1));choices=[]
    for who,row in rows[page*10:(page+1)*10]:
        choices.append((row["name"]+"\n"+who,lambda u,key=who:player_detail(p,u,key,cape_id)))
    if page:choices.append(("Previous",lambda u:players(p,u,page-1,cape_id)))
    if page+1<pages:choices.append(("Next",lambda u:players(p,u,page+1,cape_id)))
    choices.append(("Back",lambda u:home(p,u)))
    form(p,player,"TK Player Access","Previously seen players, including offline players. Use commands with a verified XUID for someone not listed.",choices)


def player_detail(p,player,who,cape_id=None):
    state=p.manager.snapshot(True); name=state["players"].get(who,{}).get("name",who)
    if cape_id:
        choices=[]
        for action,label in (("grant","Grant this cape"),("revoke","Remove direct grant"),("deny","Block this cape / all access routes"),("undeny","Remove explicit block")):
            choices.append((label,lambda u,op=action:p._manage(u,op,{"player":who,"cape":cape_id})))
        choices.append(("Back",lambda u:players(p,u,cape_id=cape_id)))
        form(p,player,name,f"Cape: {cape_id}\nDirect grants: {', '.join(state['grants'].get(who,[])) or 'none'}\nExplicit blocks: {', '.join(state['denies'].get(who,[])) or 'none'}\nRevoke does not cancel group or public access. Use Block for that.",choices)
    else:
        from .access_profile import BASE_GROUP
        member = who in state["groups"].get(BASE_GROUP, {}).get("members", [])
        def change_base(u):
            p._manage(u, "group_remove" if member else "group_add", {"group":BASE_GROUP,"player":who})
            player_detail(p,u,who)
        choices=[("Remove base collection access" if member else "Grant base collection access",change_base),
                 ("Choose a specific cape to manage",lambda u:player_capes(p,u,who))]
        for gid,g in state["groups"].items():
            if gid == BASE_GROUP: continue
            op="group_remove" if who in g["members"] else "group_add"
            def toggle(u,key=gid,action=op):
                p._manage(u,action,{"group":key,"player":who});player_detail(p,u,who)
            choices.append((f"{'Leave' if op=='group_remove' else 'Join'} {g['name']}",toggle))
        choices.append(("Back",lambda u:players(p,u)))
        form(p,player,name,who,choices)


def player_capes(p,player,who,page=0):
    capes=list(p.capes.values());pages=max(1,(len(capes)+9)//10);page=max(0,min(page,pages-1))
    choices=[(c.name,lambda u,key=c.id:player_detail(p,u,who,key)) for c in capes[page*10:(page+1)*10]]
    if page:choices.append(("Previous",lambda u:player_capes(p,u,who,page-1)))
    if page+1<pages:choices.append(("Next",lambda u:player_capes(p,u,who,page+1)))
    choices.append(("Back",lambda u:player_detail(p,u,who)))
    form(p,player,"Choose cape",who,choices)


def submissions(p,player,page=0):
    rows=[(sid,s) for sid,s in p.manager.snapshot(True)["submissions"].items() if s["status"]=="pending"]
    pages=max(1,(len(rows)+9)//10);page=max(0,min(page,pages-1))
    choices=[(s["name"]+"\n"+sid,lambda u,key=sid:review(p,u,key)) for sid,s in rows[page*10:(page+1)*10]]
    if page:choices.append(("Previous",lambda u:submissions(p,u,page-1)))
    if page+1<pages:choices.append(("Next",lambda u:submissions(p,u,page+1)))
    choices.append(("Back",lambda u:home(p,u)))
    form(p,player,"TK Approval Queue",f"{len(rows)} pending. Inspect actual pixels in the backend before approving.\nReview artwork on the cape website; native menus are text-only.",choices)


def review(p,player,sid):
    sub=p.manager.snapshot(True)["submissions"].get(sid)
    if not sub or sub["status"]!="pending":return
    ident="cape_"+sid[-12:]
    def approve(u,access,grant=False):
        p._manage(u,"approve",{"submission":sid,"id":ident,"access":access,"grant_author":grant})
    options=[("Approve / restricted (no automatic grant)",lambda u:approve(u,"restricted")),
             ("Approve / public for everyone",lambda u:approve(u,"public"))]
    if sub["identity"]:options.append(("Approve / creator-only grant",lambda u:approve(u,"restricted",True)))
    if "slot" in sub:
        options = [("Approve private slot " + str(sub["slot"]), lambda u: approve(u, "restricted", True))]
    options += [("Reject",lambda u:p._manage(u,"reject",{"submission":sid,"note":"Not approved by staff"})),
                ("Back",lambda u:submissions(p,u))]
    form(p,player,"Review: "+sub["name"],f"{sub['description']}\nCredit: {sub['author'] or 'none'}\nVerified submitter: {sub['identity'] or 'admin upload'}\nAuto ID: {ident}\nUse the browser panel for a custom ID, category, and pixel preview.",options)


def player_catalogue(p,player,page=None,category=None):
    from . import menu_ui
    if page is None and category is None:
        menu_ui.home(p, player, mode="catalogue")
    else:
        menu_ui.all_capes(p, player, page=page or 0, category=category, mode="catalogue")


def categories(p,player):
    from . import menu_ui
    menu_ui.home(p, player, mode="catalogue")
