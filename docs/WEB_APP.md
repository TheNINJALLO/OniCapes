# Oni Capes web app

[README](../README.md) · [Commands](../COMMANDS.md) · [First login](#first-login) · [Creator Studio](#create-and-submit-a-cape) · [Review](#review-a-submission) · [HTTPS setup](#share-the-app-with-players) · [Troubleshooting](#troubleshooting)

Oni Capes serves three pages from the same Endstone plugin. There is no separate website build or database to install. Staff can manage capes in the browser while players keep using the in-game wardrobe.

On the server machine, open `http://127.0.0.1:8100` and choose a page.

| Page | What you can do |
| --- | --- |
| **Catalogue** · `/` | Browse visible designs and see which ones are restricted. |
| **Creator Studio** · `/creator` | Paint, export and submit artwork. |
| **Staff panel** · `/admin` | Sign in to manage access, review uploads and edit the catalogue. |

**Playing on another device?** Open the server's HTTPS address in a browser on your phone or computer. The address `127.0.0.1` always refers to the device you're using. Once the owner has [configured a public address](#share-the-app-with-players), `/capes submit` shows the Creator Studio link in game.

## First login

1. [Install Oni Capes](../README.md#install) and start Endstone. In the server console run `capesadmin web status`. Look for `Backend running: True`. If needed, start it with `capesadmin web start`.
2. On the server machine, open `http://127.0.0.1:8100/admin`. If the catalogue appears first, choose **Admin sign in**.
3. Privately open `plugins/oni_capes/admin-login.txt` on the server. Use the initial owner username and temporary password from that file. The startup log shows the exact data directory.
4. Enter the temporary password as **Current password**. Choose and confirm a new passphrase of 12–128 characters. Select **Change password**.
5. Sign in again with the new password. The plugin removes the matching temporary login file after the change. You should now see **Player access**, **Submissions**, **Staff accounts** and **Audit**.

> [!WARNING]
> Keep `admin-login.txt`, `staff-accounts.json`, `backend-token.txt` and server backups private. The browser uses a separate staff login. Never enter a Microsoft password, Minecraft password or backend automation token into the sign-in form.

Some pages still display **The Kingdom / TK** or older testing labels. Check the running plugin version with `capesadmin status`.

## Give a player access

Since v0.11.0, players start with five Kingdom designs and unlock more through [progression](PROGRESSION.md). Look for the **base** badge in the catalogue. Use the following controls for exceptions and custom designs.

Have the player join the server once. Under **Player access**, enter their exact name in **Player name or verified XUID**. Confirm the identity and existing groups shown below the controls. For duplicate names, enter the verified `xuid:<digits>` or `uuid:<UUID>`.

| Goal | What to click |
| --- | --- |
| Restore eligibility for starter and earned capes | Select **Grant base capes**. Check that `base_capes` appears in the player's groups. |
| Give one design | Choose it in **Cape** and select **Grant**. |
| Remove a grant | Use **Revoke direct grant** for a single cape or **Remove base access** for the collection. Other access rules remain in effect. |
| Prevent one player from wearing a design | Choose the cape and select **Block**. **Remove block** restores the normal rules. |

Ask the player to reopen `/capes`. In the example below, River has base access and no individual grants. The name and ID are sample data.

<p align="center">
  <a href="assets/player-access.png"><img src="assets/player-access.png" width="720" alt="Player access showing River in the base_capes group and the buttons for individual capes and group access"></a>
</p>

### Edit a design or share it with a group

1. Under **Player access**, enter a new group ID such as `winter_winners` and a display name. Select **Create group**.
2. Select the group and the player, then choose **Add selected player**. Repeat for other recipients.
3. Open **Catalogue**, find the cape and choose **Edit catalogue entry**. Set **Access** to **Restricted**, check the group under **Allowed groups** and select **Save changes**. For a group-only design, clear **Base Capes (Bundled Collection)** if it is checked. Direct grants still apply.

**Public** clears the entry's permission and groups. **Visible in the full/public catalogue** controls whether visitors can see the artwork. A restricted cape can still be listed publicly. Turn visibility off to remove its public preview. Clearing **Enabled** stops everyone from wearing the cape.

## Staff accounts

An **Administrator** can review submissions, edit designs and manage player access. An **Owner** can also create accounts, reset passwords and disable or re-enable accounts. In-game operator status and website roles are independent.

As owner, open **Staff accounts**, enter a username, choose the role and select **Create account**. Copy the temporary password before closing the dialog and give it privately to that staff member. They must change it at first sign-in. Use **Audit** to review the last 500 management records.

## Create and submit a cape

You can do this from a second device while playing on PC, PlayStation or Xbox. There is no staff sign-in for creators. For a local test on the server machine, open `http://127.0.0.1:8100/creator`.

1. In the wardrobe, choose **My designs → Link slot 1**. You can also open the slot list with `/capes submit`. Look for the eight characters on your private map.
2. Open the server's HTTPS `/creator` address. Select **Link player** and enter the code. It expires after one hour. A successful link consumes the code, and that tab can make one submission during the remaining time. A new code invalidates any prior link.
3. Select **Outer** or **Inner**. Paint, erase, fill or sample a color. The mirror tool paints both halves, the copy button transfers the current face to the other side, and the arrows turn the preview. Thin edges follow the outer face. The model is a preview, and the final appearance depends on your in-game skin.
4. Name your design and **Save PNG** to keep a local copy. The editor keeps drafts in the tab. Save any work before closing it or linking a different player.
5. Select **Submit for review**, add optional credit or a note, confirm permission to use the art and submit. One design per slot can be pending, with a maximum of three pending submissions per player.
6. Check your in-game inbox for the decision. If staff request changes, link again to load the draft and feedback. After approval choose **My designs → Wear designs**. You can redesign the slot after 30 days. Your current design stays available until its replacement is approved.

<p align="center">
  <a href="assets/creator-phone.png"><img src="assets/creator-phone.png" width="320" alt="Phone builder with both the pixel grid and rotating cape preview"></a>
</p>

**Advanced editor** opens `/advanced` with tools for painting edges or the entire atlas. Enter an unused slot code directly when submitting from that editor. You can also import and export PNGs between editors. Files must be 64 × 32 pixels, 8-bit, non-interlaced, at most 256 KiB. The plugin includes a PNG template and a guide in `plugins/oni_capes/creator_templates/`.

## Review a submission

1. Sign in at `/admin` and open **Submissions**. Refresh if necessary.
2. Inspect both faces, the name and verified submitter. For a **Private design** use **Approve for creator** or enter actionable feedback and choose **Request changes**. Private slots stay out of the shared catalogue and optional texture pack.
3. For a shared catalogue upload, choose a unique ID with 1–48 lowercase letters, digits or underscores, starting with a letter or digit. Select **Restricted** and the relevant grants and groups, or **Public**. Clear **Show in catalogue** for a hidden entry. Choose **Approve and publish**, or leave a note and choose **Reject**.

**For a PNG sent directly to staff**, use **Submissions → Add a design for review**. Upload the PNG, supply a name and optionally identify a verified player. Choose **Upload to approval queue**. Review it as above. Without a verified player, grant access separately after approval. Staff can also [import a file from the server console](../COMMANDS.md#submissions).

Approved shared imports enter the live catalogue. **Menu delivery** tracks the separate texture pack for auxiliary menus. If that pack changes, restart and reconnect for those images. The wardrobe can show the design as soon as the player reopens it with access.

## Share the app with players

The default listener is private to the server machine. For remote players, use an HTTPS reverse proxy on the same machine. The example below uses Caddy and the placeholder hostname `capes.example.com`. Replace it with your own domain throughout.

1. Complete [first login](#first-login) privately. Point the domain's DNS records at the proxy. For the standard [Caddy HTTPS setup](https://caddyserver.com/docs/quick-starts/reverse-proxy#https-from-client-to-proxy), direct public TCP ports 80 and 443 to Caddy. Keep port 8100 private.
2. In the server console, run `capesadmin web stop`. Edit `plugins/oni_capes/backend.json`. For this example the plugin and Caddy share the same host.

```json
{
  "config_version": 3,
  "enabled": true,
  "host": "127.0.0.1",
  "port": 8100,
  "public_origin": "https://capes.example.com",
  "reverse_proxy_confirmed": true,
  "public_catalogue": true,
  "player_submissions": true
}
```

3. Add the following site to your [Caddyfile](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy). Forward the whole site, including `/api/`, using its original hostname.

```caddyfile
capes.example.com {
    reverse_proxy 127.0.0.1:8100
}
```

4. Start or reload Caddy. Run `capesadmin web start` and `capesadmin web status`. The plugin reads the new listener settings on start. A regular `capesadmin reload` leaves the running listener unchanged.
5. Open `https://capes.example.com/admin` and sign in again. From a second device, check that `https://capes.example.com/creator` loads the editor. Choose **My designs → Link slot 1** in the wardrobe and verify the address matches. Share the Creator Studio URL with players.

> [!NOTE]
> `public_origin` is the external HTTPS address only. Leave out the trailing slash, paths and query strings. Once configured, staff session cookies require HTTPS. Use the public HTTPS address for staff sign-in.

### Backend settings

The following values are the defaults on a new install.

```json
{
  "config_version": 3,
  "enabled": true,
  "host": "127.0.0.1",
  "port": 8100,
  "public_origin": "",
  "reverse_proxy_confirmed": false,
  "public_catalogue": true,
  "player_submissions": true
}
```

- Keep `config_version` at `3`. Set `enabled` to `false` to skip website startup. The wardrobe still works.
- Keep `host` at `127.0.0.1` for a proxy on the same machine. Choose a `port` from 1024 to 65535 and update the proxy target to match.
- Set `public_origin` to the HTTPS address for request checks and the in-game Creator Studio link. Binding to `0.0.0.0` also requires `reverse_proxy_confirmed` set to `true`. This flag does not install a proxy or configure a firewall.
- With `public_catalogue` enabled, visitors can browse visible, enabled designs. Turning it off also affects the initial page load in v0.10.0.
- Set `player_submissions` to `false` to disable player codes and online submissions. Players can still export PNGs.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Page will not open | Run `capesadmin web status` and check startup logs for an invalid setting or busy port. Use the exact path `/admin` or `/creator` without a trailing slash. |
| The player sees “ask staff for the Creator Studio address” | `public_origin` is empty. Complete the [HTTPS setup](#share-the-app-with-players) before sending the address to remote players. |
| Sign-in does not open automatically | Select **Admin sign in**. If `public_catalogue` is `false`, the signed-out catalogue request can fail before the dialog opens. |
| “Unrecognized host” or cross-origin error | Check the external hostname, scheme and port against `public_origin`. Serve the app and API together through the same proxy. |
| Submission code expired or invalid | Open **My designs** and link the slot again. Enter only the newest code, keep it private and check that staff enabled submissions. |
| A design is visible online but missing in game | Check **Enabled**, the player's access and explicit blocks. Reopen `/capes` after changes. Catalogue visibility alone grants no access. |
| Staff see a conflict after saving | Refresh the catalogue and review the current entry before retrying. Another staff member may have changed it. |
| Approval was interrupted | If the approved design is missing from the catalogue, use **Recover interrupted publication** on its submission. Review the returned pending entry before approving it again. |

[Back to Oni Capes](../README.md) · [Web service commands](../COMMANDS.md#web-service-and-artwork) · [Backend settings in source](../src/endstone_oni_capes/backend.py)
