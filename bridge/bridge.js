// WhatsApp groups through a linked device (Baileys, unofficial). Only for a dedicated number: it can be banned.
// Kapso keeps the private chats, on this same number or another. This process only creates groups and speaks inside them.
//   npm run pair    shows a QR code to link the number, then exits
//   npm start       serves the local API below
import { createHash, timingSafeEqual } from 'node:crypto'
import { chmodSync, existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:http'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import makeWASocket, { DisconnectReason, fetchLatestWaWebVersion, jidNormalizedUser, useMultiFileAuthState } from '@whiskeysockets/baileys'
import pino from 'pino'
import qrcode from 'qrcode-terminal'

const PAIR = process.argv.includes('--pair')
const FOLDER = process.env.GROUPS_DIR || join(dirname(fileURLToPath(import.meta.url)), '..', 'data', 'groups')
const PORT = Number(process.env.GROUPS_PORT || 8090)
const SECRET = process.env.GROUPS_SECRET || ''
const DELIVER_TO = process.env.GROUPS_WEBHOOK || 'http://127.0.0.1:8080/groups'
const OURS = join(FOLDER, 'ours.json') // groups made here. Anything else on this number is ignored.

mkdirSync(join(FOLDER, 'session'), { recursive: true, mode: 0o700 })
chmodSync(FOLDER, 0o700)
const ours = new Set(existsSync(OURS) ? JSON.parse(readFileSync(OURS, 'utf8')) : [])
let sock, open = false, wait = 1000

function remember (id) {
  ours.add(id)
  writeFileSync(OURS + '.tmp', JSON.stringify([...ours]), { mode: 0o600 })
  renameSync(OURS + '.tmp', OURS)
}

const digest = text => createHash('sha256').update(text).digest()
const allowed = given => SECRET && timingSafeEqual(digest(given || ''), digest(`Bearer ${SECRET}`))

async function deliver (event) {
  for (let attempt = 0; attempt < 5; attempt++) {
    try {
      const r = await fetch(DELIVER_TO, { method: 'POST', headers: { 'content-type': 'application/json', authorization: `Bearer ${SECRET}` }, body: JSON.stringify(event), signal: AbortSignal.timeout(10000) })
      if (r.ok) return
    } catch {}
    await new Promise(resolve => setTimeout(resolve, 1000 * 2 ** attempt))
  }
  console.error('event not delivered:', event.type)
}

async function connect () {
  const { state, saveCreds } = await useMultiFileAuthState(join(FOLDER, 'session'))
  if (!PAIR && !state.creds.me) throw new Error('No number linked. Run: npm run pair')
  const { version } = await fetchLatestWaWebVersion()
  sock = makeWASocket({ auth: state, version, logger: pino({ level: 'silent' }), markOnlineOnConnect: false, syncFullHistory: false })
  sock.ev.on('creds.update', saveCreds)
  sock.ev.on('connection.update', async ({ connection, lastDisconnect, qr }) => {
    if (qr && PAIR) {
      console.log('\nWhatsApp on the dedicated phone → Linked devices → Link a device\n')
      qrcode.generate(qr, { small: true })
    }
    if (connection === 'open') {
      open = true
      wait = 1000
      console.log('connected')
      if (PAIR) setTimeout(() => process.exit(0), 5000) // time to save the session
    }
    if (connection === 'close') {
      open = false
      const code = lastDisconnect?.error?.output?.statusCode
      if (code === DisconnectReason.loggedOut || code === DisconnectReason.forbidden) {
        console.error(`the number was unlinked or blocked (${code})`)
        process.exit(1)
      }
      console.log(`connection closed (${code}), trying again`)
      setTimeout(() => connect().catch(fail), code === DisconnectReason.restartRequired ? 0 : wait)
      wait = Math.min(wait * 2, 60000)
    }
  })
  if (PAIR) return
  sock.ev.on('messages.upsert', ({ messages, type }) => {
    if (type !== 'notify') return
    for (const m of messages) {
      const text = m.message?.conversation || m.message?.extendedTextMessage?.text
      if (m.key.fromMe || !ours.has(m.key.remoteJid) || !text) continue
      const context = m.message.extendedTextMessage?.contextInfo
      const me = [sock.user.id, sock.user.lid].filter(Boolean).map(jidNormalizedUser)
      const called = [...(context?.mentionedJid || []), context?.participant].filter(Boolean).map(jidNormalizedUser).some(j => me.includes(j))
      deliver({ type: 'message', id: m.key.id, group: m.key.remoteJid, sender: m.key.participantAlt || m.key.participant, name: m.pushName || '', text, called })
    }
  })
  sock.ev.on('group-participants.update', ({ id, participants, action }) => {
    if (ours.has(id)) deliver({ type: action, group: id, people: participants.map(p => p.phoneNumber || p.id || p) })
  })
}

const routes = {
  'GET /health': async () => ({ connected: open }),
  'POST /groups': async ({ subject, description }) => {
    const group = await sock.groupCreate(subject.slice(0, 100), [])
    remember(group.id)
    if (description) await sock.groupUpdateDescription(group.id, description)
    return { id: group.id, invite: `https://chat.whatsapp.com/${await sock.groupInviteCode(group.id)}` }
  },
  'POST /send': async ({ group, text }) => {
    if (!ours.has(group)) throw Object.assign(new Error('not our group'), { status: 404 })
    return { id: (await sock.sendMessage(group, { text })).key.id }
  }
}

function serve () {
  createServer(async (req, res) => {
    const reply = (status, body) => res.writeHead(status, { 'content-type': 'application/json' }).end(JSON.stringify(body))
    if (!allowed(req.headers.authorization)) return reply(401, { error: 'unauthorized' })
    const route = routes[`${req.method} ${req.url}`]
    if (!route) return reply(404, { error: 'no such route' })
    if (!open && req.url !== '/health') return reply(503, { error: 'WhatsApp is not connected' })
    try {
      let raw = ''
      for await (const chunk of req) if ((raw += chunk).length > 20000) return reply(413, { error: 'too long' })
      reply(200, await route(raw ? JSON.parse(raw) : {}))
    } catch (error) {
      reply(error.status || 502, { error: error.message })
    }
  }).listen(PORT, '127.0.0.1', () => console.log(`groups on 127.0.0.1:${PORT}`))
}

function fail (error) {
  console.error(error.message)
  process.exit(1)
}

if (!PAIR && !SECRET) fail(new Error('GROUPS_SECRET is missing'))
connect().then(() => PAIR || serve()).catch(fail)
