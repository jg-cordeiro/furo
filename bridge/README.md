# Groups

furo hosts group conversations from a second WhatsApp number, linked like WhatsApp Web with [Baileys](https://github.com/WhiskeySockets/Baileys).

**This is not an official API.** Meta's own group API needs an Official Business Account, so this is a workaround that goes against WhatsApp's terms:
the number can be banned at any time. Use a number only for this, never your own. The private chats stay on the official number.

1. `npm ci && npm run pair`, then read the QR code with the dedicated phone (Linked devices).
2. Set `GROUPS_SECRET` in `.env` (`openssl rand -hex 32`).
3. Move `data/groups` to the Sprite, in `~/furo/data/groups`, and deploy. The folder gives full access to the account: treat it as a password,
   and never run the same session in two places.

The bridge only reads the groups it created. `furo start-group "space exploration" PHONE PHONE` invites readers to a new one.
