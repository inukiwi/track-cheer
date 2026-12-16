import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import {
  formatUsernameForUrl,
  getUserDisplayName,
  getUserInitials,
  getUserProfileRoute,
  MAX_USERNAME_LENGTH,
  normalizeUsername,
  validateUsername,
} from '../user.ts'

describe('username validation and normalization', () => {
  it('trims surrounding whitespace while preserving case', () => {
    assert.equal(normalizeUsername('  Trail_Runner-1  '), 'Trail_Runner-1')
    assert.equal(formatUsernameForUrl('  Trail_Runner-1  '), 'trail_runner-1')
  })

  it('accepts URL-safe alphanumeric, hyphen, and underscore usernames', () => {
    assert.equal(validateUsername('Runner_1-2'), null)
    assert.equal(validateUsername('a'.repeat(MAX_USERNAME_LENGTH)), null)
  })

  it('rejects empty, over-long, or non-URL-safe usernames', () => {
    assert.ok(validateUsername('   '))
    assert.ok(validateUsername('a'.repeat(MAX_USERNAME_LENGTH + 1)))
    assert.ok(validateUsername('Runner One'))
    assert.ok(validateUsername('runner.one'))
    assert.ok(validateUsername('runner/one'))
    assert.ok(validateUsername('runner@example'))
    assert.equal(validateUsername('me'), 'This username is reserved')
    assert.equal(validateUsername('ME'), 'This username is reserved')
    assert.equal(validateUsername('  Me  '), 'This username is reserved')
  })
})

describe('getUserDisplayName', () => {
  it('returns the trimmed display_name when present', () => {
    assert.equal(
      getUserDisplayName({ username: 'runner1', display_name: '  Jane Runner  ' }),
      'Jane Runner',
    )
  })

  it('falls back to username when display_name is null, empty, or whitespace', () => {
    assert.equal(getUserDisplayName({ username: 'runner1', display_name: null }), 'runner1')
    assert.equal(getUserDisplayName({ username: 'runner1', display_name: '' }), 'runner1')
    assert.equal(getUserDisplayName({ username: 'runner1', display_name: '   ' }), 'runner1')
  })

  it('returns an empty string when user is null or undefined', () => {
    assert.equal(getUserDisplayName(null), '')
    assert.equal(getUserDisplayName(undefined), '')
  })
})

describe('getUserInitials', () => {
  it('derives two initials from multi-word display names', () => {
    assert.equal(getUserInitials({ username: 'runner1', display_name: 'Jane Doe' }), 'JD')
    assert.equal(getUserInitials({ username: 'runner1', display_name: '  alice smith-jones ' }), 'AS')
  })

  it('uses first two characters for single-word names or usernames', () => {
    assert.equal(getUserInitials({ username: 'runner1', display_name: 'Alex' }), 'AL')
    assert.equal(getUserInitials({ username: 'runner1', display_name: null }), 'RU')
  })

  it('falls back to ? when user is missing', () => {
    assert.equal(getUserInitials(null), '?')
    assert.equal(getUserInitials(undefined), '?')
  })
})

describe('getUserProfileRoute', () => {
  it('returns canonical lowercase user-profile route', () => {
    assert.deepEqual(getUserProfileRoute('  Trail_Runner-1  '), {
      name: 'user-profile',
      params: { username: 'trail_runner-1' },
    })
  })
})
