import assert from 'node:assert/strict'
import { test } from 'node:test'

import { escapeHtml } from '../format.ts'

test('escapeHtml: 转义 tooltip 中的 HTML 元字符', () => {
  assert.equal(
    escapeHtml('<img src=x onerror="alert(1)">'),
    '&lt;img src=x onerror=&quot;alert(1)&quot;&gt;',
  )
  assert.equal(escapeHtml("A&B'C"), 'A&amp;B&#39;C')
  assert.equal(escapeHtml(null), '')
})
