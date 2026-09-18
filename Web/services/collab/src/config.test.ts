import { describe, expect, it } from 'vitest'
import { loadConfig } from './config'

const required = {
  DATABASE_URL: 'postgresql://collab_svc@localhost:5432/uml',
  JWKS_URL: 'http://auth:8081/keys',
  INTERNAL_TOKEN: 'x'.repeat(32),
}

describe('the configuration', () => {
  it('fills in the defaults of a normal deployment', () => {
    const config = loadConfig(required)

    expect(config).toMatchObject({
      PORT: 1234,
      INTERNAL_PORT: 1235,
      JWT_ISSUER: 'uml-auth',
      COLLAB_AUDIENCE: 'uml-collab',
      EVENTS_EXCHANGE: 'uml.events',
    })
    expect(config.REDIS_URL).toBeUndefined()
    expect(config.RABBIT_URL).toBeUndefined()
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

  /** A short shared secret is worse than none: it looks like protection while being guessable. */
  it('refuses an internal token that is too short to be a secret', () => {
    expect(() => loadConfig({ ...required, INTERNAL_TOKEN: 'short' })).toThrow(/INTERNAL_TOKEN/)
  })

  it('turns on the project.deleted consumer when a broker is named', () => {
    expect(loadConfig({ ...required, RABBIT_URL: 'amqp://uml@rabbitmq:5672' }).RABBIT_URL).toBe(
      'amqp://uml@rabbitmq:5672',
    )
  })

  it('refuses a key set address that is not a URL', () => {
    expect(() => loadConfig({ ...required, JWKS_URL: 'auth:8081' })).toThrow(/JWKS_URL/)
  })
})
