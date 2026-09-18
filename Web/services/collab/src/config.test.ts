import { describe, expect, it } from 'vitest'
import { loadConfig } from './config'

const required = { DATABASE_URL: 'postgresql://collab_svc@localhost:5432/uml', JWKS_URL: 'http://auth:8081/keys' }

describe('the configuration', () => {
  it('fills in the defaults of a normal deployment', () => {
    const config = loadConfig(required)

    expect(config).toMatchObject({ PORT: 1234, JWT_ISSUER: 'uml-auth', COLLAB_AUDIENCE: 'uml-collab' })
    expect(config.REDIS_URL).toBeUndefined()
  })

  /** `REDIS_URL: ${COLLAB_REDIS_URL:-}` in compose sends an empty string, which means the variable was not set. */
  it('reads an empty variable as absent rather than as a value', () => {
    const config = loadConfig({ ...required, REDIS_URL: '' })

    expect(config.REDIS_URL).toBeUndefined()
  })

  it('turns on scale-out when Redis is named', () => {
    const config = loadConfig({ ...required, REDIS_URL: 'redis://redis:6379' })

    expect(config.REDIS_URL).toBe('redis://redis:6379')
  })

  it('refuses to start when a required setting is missing, and says which', () => {
    expect(() => loadConfig({ JWKS_URL: required.JWKS_URL })).toThrow(/DATABASE_URL/)
  })

  it('refuses a key set address that is not a URL', () => {
    expect(() => loadConfig({ ...required, JWKS_URL: 'auth:8081' })).toThrow(/JWKS_URL/)
  })
})
