// The room relay: a SQLite-backed Durable Object per room pairs one host with its guests and
// forwards their end-to-end encrypted bytes. Invite pages and Android links come from configuration.
import { DurableObject } from "cloudflare:workers"

const roomPath = /^\/v1\/([a-f0-9]{32})$/
const tokenFormat = /^[a-f0-9]{64}$/
const peerFormat = /^[a-f0-9]{32}$/
const headerLimit = 192
const recordLimit = 32768
const maxGuests = 7
const maxPending = 8
const routeMilliseconds = 12000
const roomMilliseconds = 12 * 60 * 60 * 1000
const encoder = new TextEncoder()
const decoder = new TextDecoder("utf-8", { fatal: true })

// Each app that shares invites on this relay declares its page in the INVITE_PAGES
// variable, and its Android signing keys in ANDROID_APPS (wrangler "vars"):
//   INVITE_PAGES: [{ "path": "/join", "scheme": "example", "app": "Example", "title": "Join an Example room",
//                   "description": "…", "paste": "Join → Paste invite", "local": "…", "colors": { … } }]
//   ANDROID_APPS: [{ "package": "com.example.app", "fingerprints": ["AB:CD:…"] }]
// Nothing app-specific lives in this file.
const pageDefaults = {
  lang: "en",
  fallback: "If the app doesn’t open, copy the full address above and use",
  invalid: "This invite is missing or incomplete. Ask the host to send it again.",
  description: "You’ve been invited to join.",
  paste: "Join → Paste invite",
  local: "Connect to the host’s Wi-Fi or hotspot first if this is a local Wi-Fi room.",
  colors: {
    background: "#f7f0df", ink: "#243d31", button: "#244b3b", buttonInk: "#ffffff",
    darkBackground: "#172a23", darkInk: "#f7f0df", headingFont: "Georgia,serif",
  },
}
const pagePath = /^\/[A-Za-z0-9_-]{1,32}$/
const schemeFormat = /^[a-z][a-z0-9+.-]{0,31}$/
const colorFormat = /^(?:#[0-9A-Fa-f]{3,8}|[A-Za-z ,'"-]{1,64})$/
const inviteToken = /^(?:o(?:[A-Za-z0-9_-]{64}|[A-Za-z0-9_-]{107})|l[A-Za-z0-9_-]{1,512}|[A-Za-z0-9_-]{32,512})$/
const pageSecurity = {
  "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
  "X-Robots-Tag": "noindex, nofollow",
}

function escapeHTML(value) {
  return String(value).replace(/[&<>"']/g, character => `&#${character.charCodeAt(0)};`)
}

function parseSetting(value, fallback) {
  if (value === undefined || value === null || value === "") return fallback
  return typeof value === "string" ? JSON.parse(value) : value
}

function invitePages(env) {
  const pages = new Map()
  for (const entry of parseSetting(env.INVITE_PAGES, [])) {
    if (!pagePath.test(entry?.path ?? "") || !schemeFormat.test(entry?.scheme ?? "") || !entry.app) continue
    const colors = { ...pageDefaults.colors }
    for (const [key, value] of Object.entries(entry.colors ?? {})) {
      if (key in colors && colorFormat.test(String(value))) colors[key] = String(value)
    }
    const lang = entry.lang === "fr" ? "fr" : "en"
    pages.set(entry.path, { ...pageDefaults, title: `Join ${entry.app}`, ...entry, colors, lang })
  }
  return pages
}

function invitePage(page) {
  const c = page.colors
  return `<!doctype html>
<html lang="${page.lang}"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>${escapeHTML(page.title)}</title><script defer src="${page.path}.js"></script>
<meta name="description" content="${escapeHTML(page.description)}">
<style>html{color-scheme:light dark}body{margin:0;min-height:100dvh;display:grid;place-items:center;
font:1.12rem/1.55 system-ui;background:${c.background};color:${c.ink}}main{max-width:32rem;padding:2rem}
h1{font:700 clamp(2rem,7vw,3.25rem)/1.12 ${c.headingFont}}p{margin:0 0 1rem}
a{display:inline-block;padding:.6rem 1.1rem;border-radius:.45rem;background:${c.button};color:${c.buttonInk};font-weight:700}
[hidden]{display:none}
@media(prefers-color-scheme:dark){body{background:${c.darkBackground};color:${c.darkInk}}}</style>
<main><h1>${escapeHTML(page.title)}</h1><p><a id="open" hidden>${escapeHTML(page.open || `Open ${page.app}`)}</a></p>
<p id="local" hidden>${escapeHTML(page.local)}</p>
<p id="fallback">${escapeHTML(page.fallback)} <strong>${escapeHTML(page.paste)}</strong> ${page.lang === "fr" ? "dans" : "in"} ${escapeHTML(page.app)}.</p>
<p id="invalid" hidden>${escapeHTML(page.invalid)}</p></main></html>`
}

function openInvite(page) {
  return `const scheme = ${JSON.stringify(page.scheme)}
const token = location.hash.slice(1)
function decoded(text) {
  try { return atob(text.replaceAll("-", "+").replaceAll("_", "/")) } catch { return "" }
}
if (${inviteToken}.test(token)) {
  const link = document.getElementById("open")
  link.href = scheme + "://invite/#" + token
  link.hidden = false
  // Online tokens start with "o"; other tokens carry a base64url native link, tagged "l" or untagged.
  const native = token.startsWith("o") ? "" : decoded(token.startsWith("l") ? token.slice(1) : token)
  document.getElementById("local").hidden = !native.startsWith(scheme + "://join")
} else {
  document.getElementById("fallback").hidden = true
  document.getElementById("invalid").hidden = false
}`
}

function androidLinks(env) {
  return JSON.stringify(parseSetting(env.ANDROID_APPS, []).filter(app => app?.package).map(app => ({
    relation: ["delegate_permission/common.handle_all_urls"],
    target: { namespace: "android_app", package_name: app.package, sha256_cert_fingerprints: app.fingerprints ?? [] },
  })))
}

function staticContent(body, type, method, extra = {}) {
  return new Response(method === "HEAD" ? null : body, { headers: {
    "Content-Type": type,
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    ...extra,
  } })
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url)
    if (!url.search && ["GET", "HEAD"].includes(request.method)) {
      if (url.pathname === "/.well-known/assetlinks.json") {
        return staticContent(androidLinks(env), "application/json", request.method)
      }
      const pages = invitePages(env)
      const page = pages.get(url.pathname)
      if (page) return staticContent(invitePage(page), "text/html; charset=utf-8", request.method, pageSecurity)
      const script = url.pathname.endsWith(".js") ? pages.get(url.pathname.slice(0, -3)) : undefined
      if (script) return staticContent(openInvite(script), "text/javascript; charset=utf-8", request.method)
    }
    const room = roomPath.exec(url.pathname)?.[1]
    if (request.method !== "GET" || !room || url.search) {
      return new Response(null, { status: 404 })
    }
    if (request.headers.get("Upgrade")?.toLowerCase() !== "websocket") {
      return new Response(null, { status: 426, headers: { Upgrade: "websocket" } })
    }
    const address = request.headers.get("CF-Connecting-IP") || "local"
    if (!(await env.CONNECTIONS.limit({ key: address })).success) {
      return new Response(null, { status: 429 })
    }
    return env.ROOMS.get(env.ROOMS.idFromName(room)).fetch(request)
  },
}

export class RelayRoom extends DurableObject {
  async fetch(request) {
    const now = Date.now()
    this.#expire(now)
    const records = this.#sockets()
    if (records.length >= 1 + 2 * maxGuests + maxPending ||
        records.filter(({ state }) => state.role === "pending").length >= maxPending) {
      return new Response(null, { status: 503 })
    }

    const [client, server] = Object.values(new WebSocketPair())
    this.ctx.acceptWebSocket(server)
    const deadline = now + routeMilliseconds
    server.serializeAttachment({
      role: "pending", room: roomPath.exec(new URL(request.url).pathname)[1], deadline,
    })
    const alarm = await this.ctx.storage.getAlarm()
    if (alarm === null || alarm > deadline) {
      await this.ctx.storage.setAlarm(deadline)
    }
    return new Response(null, { status: 101, webSocket: client })
  }

  webSocketMessage(socket, message) {
    const state = socket.deserializeAttachment()
    if (!state) return
    if (state.deadline <= Date.now()) {
      this.#remove(socket, state)
      return
    }
    if (!(message instanceof ArrayBuffer) || message.byteLength === 0 || message.byteLength > recordLimit) {
      this.#remove(socket, state, 1002)
      return
    }
    if (state.role === "pending") {
      this.#route(socket, state, message)
      return
    }
    const paired = this.#partner(state)
    if (!paired) {
      this.#remove(socket, state, 1002)
      return
    }
    this.#send(paired.socket, message)
  }

  #route(socket, state, message) {
    let header
    try {
      if (message.byteLength <= headerLimit) header = decoder.decode(message)
    } catch {
      this.#unavailable(socket)
      return
    }
    if (!header?.endsWith("\n")) {
      this.#unavailable(socket)
      return
    }
    const text = header.slice(0, -1)
    const [version, command, room, ...args] = text.split(" ")
    // The routing version keeps its original value; clients of every app send it.
    if (/[^ -~]/.test(text) || version !== "CATCADE1" || room !== state.room) {
      this.#unavailable(socket)
      return
    }
    const records = this.#sockets()
    const host = records.find(entry => entry.state.role === "host")
    if (command === "HOST" && args.length === 1 && tokenFormat.test(args[0]) && !host) {
      socket.serializeAttachment({
        role: "host", token: args[0], deadline: Date.now() + roomMilliseconds,
      })
      this.#send(socket, encoder.encode("OK\n"))
      return
    }
    if (!host || host.state.deadline <= Date.now()) {
      this.#unavailable(socket)
      return
    }
    if (command === "JOIN" && args.length === 0) {
      const guests = records.filter(entry => ["waiting", "guest"].includes(entry.state.role))
      if (guests.length < maxGuests) {
        const peer = crypto.randomUUID().replaceAll("-", "")
        socket.serializeAttachment({ role: "waiting", peer, deadline: state.deadline })
        this.#send(host.socket, encoder.encode("GUEST " + peer + "\n"))
        return
      }
    }
    if (command === "LINK" && args.length === 2 && tokenFormat.test(args[0]) && peerFormat.test(args[1]) &&
        crypto.subtle.timingSafeEqual(encoder.encode(args[0]), encoder.encode(host.state.token))) {
      const guest = records.find(entry => entry.state.role === "waiting" && entry.state.peer === args[1])
      if (guest && guest.state.deadline > Date.now()) {
        const deadline = host.state.deadline
        socket.serializeAttachment({ role: "link", peer: args[1], deadline })
        guest.socket.serializeAttachment({ role: "guest", peer: args[1], deadline })
        this.#send(socket, encoder.encode("OK\n"))
        this.#send(guest.socket, encoder.encode("OK\n"))
        return
      }
    }
    this.#unavailable(socket)
  }

  #sockets() {
    return this.ctx.getWebSockets().flatMap(socket => {
      const state = socket.deserializeAttachment()
      return state && socket.readyState === WebSocket.OPEN ? [{ socket, state }] : []
    })
  }

  #partner(state) {
    const role = state.role === "guest" ? "link" : state.role === "link" ? "guest" : null
    return role && this.#sockets().find(entry => entry.state.role === role && entry.state.peer === state.peer)
  }

  #send(socket, packet) {
    try {
      socket.send(packet)
    } catch {
      this.#remove(socket, socket.deserializeAttachment())
    }
  }

  #close(socket, code) {
    socket.serializeAttachment(null)
    if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CLOSING) socket.close(code)
  }

  #unavailable(socket) {
    this.#send(socket, encoder.encode("UNAVAILABLE\n"))
    this.#close(socket, 1000)
  }

  #remove(socket, state, code = 1000) {
    this.#close(socket, code)
    if (state?.role === "host") {
      for (const other of this.#sockets()) this.#close(other.socket, 1000)
    } else if (state) {
      const paired = this.#partner(state)
      if (paired) this.#close(paired.socket, 1000)
    }
  }

  webSocketClose(socket) {
    this.#remove(socket, socket.deserializeAttachment())
  }

  webSocketError(socket) {
    this.#remove(socket, socket.deserializeAttachment(), 1011)
  }

  #expire(now) {
    for (const { socket, state } of this.#sockets()) {
      if (state.deadline > now) continue
      if (state.role === "pending" || state.role === "waiting") {
        this.#unavailable(socket)
      } else {
        this.#remove(socket, state)
      }
    }
  }

  async alarm() {
    this.#expire(Date.now())
    const next = Math.min(...this.#sockets().map(entry => entry.state.deadline))
    if (Number.isFinite(next)) await this.ctx.storage.setAlarm(next)
  }
}
