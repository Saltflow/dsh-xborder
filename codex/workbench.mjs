import { createServer } from 'node:http'
import { readFile } from 'node:fs/promises'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const packageRoot = fileURLToPath(new URL('.', import.meta.url))
let sourceRoot = packageRoot
try {
  sourceRoot = await readFile(join(packageRoot, 'dev-source.txt'), 'utf8')
} catch (error) {
  if (error.code !== 'ENOENT') throw error
}
const { apply } = await import(pathToFileURL(join(sourceRoot, 'index.js')).href)

const assets = new Map([
  ['/react.js', 'vendor/react.js'], ['/react-dom.js', 'vendor/react-dom.js'],
  ['/bootstrap.js', 'bootstrap.js'], ['/client.js', 'client.js'],
])
const html = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>XBorder 跨市场投研</title><style>body{margin:0;font-family:system-ui,sans-serif}</style>
</head><body><div id="root"></div>${[...assets.keys()].map(path =>
  `<script defer src="${path}"></script>`).join('')}</body></html>`
const routes = new Map()
const server = createServer(async (request, response) => {
  const host = '127.0.0.1:' + server.address().port
  if (request.headers.host !== host ||
      (request.headers.origin && request.headers.origin !== 'http://' + host) ||
      request.headers['sec-fetch-site'] === 'cross-site' && request.url !== '/') {
    response.writeHead(403).end()
    return
  }
  try {
    const route = routes.get(request.url)
    if (route) {
      await route(request, response)
    } else if (request.method !== 'GET' && request.method !== 'HEAD') {
      response.writeHead(405).end()
    } else if (request.url === '/') {
      response.setHeader('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'")
      response.writeHead(200, { 'content-type': 'text/html; charset=utf-8' }).end(html)
    } else if (assets.has(request.url)) {
      const data = await readFile(join(request.url === '/client.js' ? sourceRoot : packageRoot, assets.get(request.url)))
      response.writeHead(200, { 'content-type': 'text/javascript; charset=utf-8' }).end(data)
    } else {
      response.writeHead(404).end()
    }
  } catch (error) {
    console.error(error.message)
    if (!response.headersSent) response.writeHead(500)
    response.end()
  }
})
apply({
  effect: (install) => install(),
  webServer: {
    register: ({ path, handler }) => routes.set(path, handler),
    getOrigin: () => 'http://127.0.0.1:' + server.address().port,
  },
}, { pythonCommand: process.env.XBORDER_PYTHON })
server.listen(0, '127.0.0.1', () => console.log('http://127.0.0.1:' + server.address().port))
