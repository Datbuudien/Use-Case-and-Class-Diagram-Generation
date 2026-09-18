import { createServer, type Server } from 'node:http'
import { exportJWK, generateKeyPair, SignJWT, type CryptoKey } from 'jose'
import { randomUUID } from 'node:crypto'

const ISSUER = 'uml-auth'
const AUDIENCE = 'uml-collab'

/**
 * Stands in for the auth service: publishes a key set and signs collaboration tokens. Using a real key and a real
 * endpoint means the server verifies signature, issuer, audience and expiry exactly as it does in production —
 * mocking the verifier would leave all of that untested.
 */
export class FakeAuthServer {
  private constructor(
    private readonly http: Server,
    private readonly privateKey: CryptoKey,
    readonly jwksUrl: string,
  ) {}

  static async start(): Promise<FakeAuthServer> {
    const { publicKey, privateKey } = await generateKeyPair('RS256', { extractable: true })
    const jwk = { ...(await exportJWK(publicKey)), alg: 'RS256', use: 'sig', kid: 'test-key' }
    const body = JSON.stringify({ keys: [jwk] })

    const http = createServer((request, response) => {
      if (request.url === '/.well-known/jwks.json') {
        response.writeHead(200, { 'Content-Type': 'application/json' })
        response.end(body)
        return
      }
      response.writeHead(404).end()
    })
    await new Promise<void>((ready) => http.listen(0, '127.0.0.1', ready))
    const address = http.address()
    if (address === null || typeof address === 'string') throw new Error('the fake auth server has no port')
    return new FakeAuthServer(http, privateKey, `http://127.0.0.1:${address.port}/.well-known/jwks.json`)
  }

  /** A collaboration token as the project service would have asked auth to mint it. */
  token(options: {
    projectId: string
    userId?: string
    role?: 'owner' | 'editor' | 'viewer'
    audience?: string
    issuer?: string
    expiresIn?: string
  }): Promise<string> {
    return new SignJWT({ pid: options.projectId, role: options.role ?? 'editor' })
      .setProtectedHeader({ alg: 'RS256', kid: 'test-key' })
      .setSubject(options.userId ?? randomUUID())
      .setIssuer(options.issuer ?? ISSUER)
      .setAudience(options.audience ?? AUDIENCE)
      .setIssuedAt()
      .setExpirationTime(options.expiresIn ?? '5m')
      .sign(this.privateKey)
  }

  /** A token that expired five minutes ago, the way a browser left open over lunch would present. */
  expiredToken(projectId: string): Promise<string> {
    return new SignJWT({ pid: projectId, role: 'editor' })
      .setProtectedHeader({ alg: 'RS256', kid: 'test-key' })
      .setSubject(randomUUID())
      .setIssuer(ISSUER)
      .setAudience(AUDIENCE)
      .setIssuedAt(Math.floor(Date.now() / 1000) - 1200)
      .setExpirationTime(Math.floor(Date.now() / 1000) - 300)
      .sign(this.privateKey)
  }

  async stop(): Promise<void> {
    await new Promise<void>((done) => this.http.close(() => done()))
  }
}
