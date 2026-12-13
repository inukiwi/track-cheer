import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import { getRaceRoute } from '../race.ts'

describe('getRaceRoute', () => {
  it('returns the lowercase user slug route when username and slug are present', () => {
    assert.deepEqual(
      getRaceRoute({
        uid: '1234',
        slug: 'Amsterdam-Marathon',
        username: 'Trail_Runner-1',
      }),
      {
        name: 'race',
        params: {
          username: 'trail_runner-1',
          slug: 'amsterdam-marathon',
        },
      },
    )
  })

  it('uses fallbackUsername when username is absent', () => {
    assert.deepEqual(
      getRaceRoute(
        {
          uid: '1234',
          slug: 'city-10k',
          username: null,
        },
        'Alice_Runner',
      ),
      {
        name: 'race',
        params: {
          username: 'alice_runner',
          slug: 'city-10k',
        },
      },
    )
  })

  it('falls back to race-by-uid when username or slug is missing', () => {
    assert.deepEqual(
      getRaceRoute({
        uid: '1234',
        slug: 'city-10k',
        username: null,
      }),
      {
        name: 'race-by-uid',
        params: { uid: '1234' },
      },
    )
    assert.deepEqual(
      getRaceRoute(
        {
          uid: '1234',
          slug: '',
          username: 'alice',
        },
        'alice',
      ),
      {
        name: 'race-by-uid',
        params: { uid: '1234' },
      },
    )
  })
})
