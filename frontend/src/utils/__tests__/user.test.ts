import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import { getUserDisplayName } from '../user.ts'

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
