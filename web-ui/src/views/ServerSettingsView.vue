<script setup lang="ts">
import LoadingState from '../components/LoadingState.vue'
import PageShell from '../components/PageShell.vue'
// 服务器设置页面：列出通达信行情服务器、测速、点选切换。
// 解决"有些 IP 能连通有些不能"的问题——不同地区/运营商对各服务器连通性不同。
import { onMounted, ref } from 'vue'
import {
  addServerHost,
  fetchFutuStatus,
  fetchServerHosts,
  formatError,
  removeServerHost,
  saveFutuConfig,
  testFutu,
  testServerHosts,
  switchServerHost,
} from '../api'
import type { FutuStatus, ServerHostInfo } from '../types'

const hosts = ref<ServerHostInfo[]>([])
const currentHost = ref('')
const loading = ref(false)
const testing = ref(false)
const switchingHost = ref<string | null>(null)
const error = ref('')
const message = ref('')
const newHost = ref('')
const adding = ref(false)
const removingHost = ref<string | null>(null)

// 富途桌面端 WebAPI：港美股首选数据源，配置保存在 settings.db，保存即热更新。
const futu = ref<FutuStatus | null>(null)
const futuAppKey = ref('')
const futuBaseUrl = ref('')
const futuEnabled = ref(true)
const futuSaving = ref(false)
const futuTesting = ref(false)
const futuMessage = ref('')
const futuError = ref('')

onMounted(() => {
  loadHosts()
  loadFutu()
})

async function loadFutu() {
  try {
    const status = await fetchFutuStatus()
    futu.value = status
    futuBaseUrl.value = status.base_url
    futuEnabled.value = status.enabled
  } catch (e) {
    futuError.value = formatError(e)
  }
}

async function saveFutu() {
  if (futuSaving.value) return
  futuSaving.value = true
  futuError.value = ''
  futuMessage.value = ''
  try {
    futu.value = await saveFutuConfig({
      app_key: futuAppKey.value.trim() || undefined,
      base_url: futuBaseUrl.value.trim() || undefined,
      enabled: futuEnabled.value,
    })
    futuAppKey.value = ''
    futuMessage.value = futu.value.active ? '已保存并接入富途' : '已保存；当前未启用或地址为空'
  } catch (e) {
    futuError.value = formatError(e)
  } finally {
    futuSaving.value = false
  }
}

async function runFutuTest() {
  if (futuTesting.value) return
  futuTesting.value = true
  futuError.value = ''
  futuMessage.value = ''
  try {
    const result = await testFutu()
    if (result.ok) {
      futuMessage.value = `连接正常（${result.elapsed_ms ?? 0} ms）`
    } else {
      futuError.value = result.message
    }
  } catch (e) {
    futuError.value = formatError(e)
  } finally {
    futuTesting.value = false
  }
}

async function loadHosts() {
  loading.value = true
  error.value = ''
  try {
    const resp = await fetchServerHosts()
    hosts.value = resp.hosts
    currentHost.value = resp.current_host
  } catch (e) {
    error.value = formatError(e)
  } finally {
    loading.value = false
  }
}

async function testAll() {
  testing.value = true
  error.value = ''
  message.value = '正在测速，请稍候...'
  try {
    const results = await testServerHosts()
    // 合并测速结果到 hosts（保留 is_current 标记）
    const latencyMap = new Map(results.map((r) => [r.host, r]))
    hosts.value = hosts.value.map((h) => {
      const tested = latencyMap.get(h.host)
      return tested
        ? { ...tested, is_current: h.is_current }
        : { ...h, latency_ms: null, reachable: false }
    })
    // 按可达+延迟排序
    hosts.value.sort((a, b) => {
      if (a.reachable !== b.reachable) return a.reachable ? -1 : 1
      return (a.latency_ms ?? 999999) - (b.latency_ms ?? 999999)
    })
    const reachable = results.filter((r) => r.reachable).length
    message.value = `测速完成：${reachable}/${results.length} 个服务器可达`
  } catch (e) {
    error.value = formatError(e)
    message.value = ''
  } finally {
    testing.value = false
  }
}

async function switchHost(host: string) {
  switchingHost.value = host
  error.value = ''
  message.value = ''
  try {
    const result = await switchServerHost(host)
    if (result.ok) {
      currentHost.value = host
      // 更新 is_current 标记
      hosts.value = hosts.value.map((h) => ({ ...h, is_current: h.host === host }))
      message.value = result.message
    } else {
      error.value = result.message
    }
  } catch (e) {
    error.value = formatError(e)
  } finally {
    switchingHost.value = null
  }
}

async function addHost() {
  const h = newHost.value.trim()
  if (!h || adding.value) return
  adding.value = true
  error.value = ''
  message.value = ''
  try {
    const resp = await addServerHost(h)
    hosts.value = resp.hosts
    currentHost.value = resp.current_host
    newHost.value = ''
    message.value = `已新增服务器 ${h}`
  } catch (e) {
    error.value = formatError(e)
  } finally {
    adding.value = false
  }
}

async function removeHost(host: string) {
  if (removingHost.value) return
  removingHost.value = host
  error.value = ''
  message.value = ''
  try {
    const resp = await removeServerHost(host)
    hosts.value = resp.hosts
    currentHost.value = resp.current_host
    message.value = `已删除服务器 ${host}`
  } catch (e) {
    error.value = formatError(e)
  } finally {
    removingHost.value = null
  }
}

function latencyColor(ms: number | null): string {
  if (ms === null) return 'var(--text-dim)'
  if (ms < 100) return 'var(--down)'
  if (ms < 300) return 'var(--accent)'
  return 'var(--up)'
}

function latencyText(ms: number | null): string {
  if (ms === null) return '—'
  return `${ms} ms`
}
</script>

<template>
  <PageShell title="服务器设置" desc="通达信服务器测速切换，以及港美股富途桌面端 WebAPI 接入配置">
    <div class="layout">
    <aside class="config-panel">
      <div class="current-host">
        <span class="label">当前服务器</span>
        <span class="host-value">{{ currentHost || '未连接' }}</span>
      </div>
      <button class="btn-test" :disabled="testing || loading" @click="testAll">
        {{ testing ? '测速中...' : '测试全部服务器' }}
      </button>
      <div class="add-box">
        <input
          v-model="newHost"
          class="add-input mono"
          placeholder="新增服务器 IP/域名"
          @keyup.enter="addHost"
        />
        <button class="btn-add" :disabled="adding || !newHost.trim()" @click="addHost">
          {{ adding ? '新增中...' : '＋ 新增' }}
        </button>
      </div>
      <p class="hint">
        点击"测试全部"测速各服务器延迟，然后点"使用"切换到最快或可用的服务器。
        切换后立即生效，无需重启。
      </p>
      <div v-if="message" class="message">{{ message }}</div>
      <div v-if="error" class="error-banner">⚠ {{ error }}</div>
    </aside>

    <main class="report-panel">
      <section class="futu-card">
        <div class="futu-head">
          <div>
            <h2>富途桌面端（港美股）</h2>
            <p class="hint">
              港美股首选数据源，异常或空表自动回落 TDX 扩展栈。先在本机富途桌面端
              「设置 → 外部接口」开启 HTTP（默认 127.0.0.1:22222），AppKey 与桌面端一致。
            </p>
          </div>
          <span
            class="futu-badge"
            :class="futu?.active ? 'is-ok' : futu?.configured ? 'is-warn' : ''"
          >
            {{ futu?.active ? '已接入' : futu?.configured ? '已配置未启用' : '未配置' }}
          </span>
        </div>
        <div class="futu-grid">
          <label class="futu-field">
            <span>AppKey</span>
            <input
              v-model="futuAppKey"
              class="add-input"
              :placeholder="futu?.app_key_masked ? `已配置 ${futu.app_key_masked}，重填可覆盖` : '留空表示桌面端未启用 AppKey 校验'"
            />
          </label>
          <label class="futu-field">
            <span>HTTP 地址</span>
            <input v-model="futuBaseUrl" class="add-input" placeholder="http://127.0.0.1:22222" />
          </label>
          <label class="futu-check">
            <input v-model="futuEnabled" type="checkbox" />
            启用富途链路
          </label>
        </div>
        <div class="futu-actions">
          <button
            class="btn-test"
            :disabled="futuSaving || !futuBaseUrl.trim()"
            @click="saveFutu"
          >
            {{ futuSaving ? '保存中...' : '保存并热更新' }}
          </button>
          <button
            class="btn-switch"
            :disabled="!futu?.active || futuTesting"
            @click="runFutuTest"
          >
            {{ futuTesting ? '自检中...' : '连接自检' }}
          </button>
          <span v-if="futuMessage" class="futu-message">{{ futuMessage }}</span>
        </div>
        <div v-if="futuError" class="error-banner">⚠ {{ futuError }}</div>
        <div v-if="futu?.error" class="error-banner">⚠ {{ futu.error }}</div>
      </section>

      <table class="host-table">
        <thead>
          <tr>
            <th>服务器 IP</th>
            <th>延迟</th>
            <th>状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="loading">
            <td colspan="4">
              <LoadingState label="服务器列表加载中…" compact :lines="2" />
            </td>
          </tr>
          <tr v-else-if="hosts.length === 0">
            <td colspan="4" class="empty">暂无服务器列表</td>
          </tr>
          <tr
            v-for="h in hosts"
            :key="h.host"
            :class="{ 'is-current': h.is_current, 'is-unreachable': !h.reachable && h.latency_ms === null && testing === false && hosts.some(x => x.latency_ms !== null) }"
          >
            <td class="host-ip">{{ h.host }}</td>
            <td class="latency" :style="{ color: latencyColor(h.latency_ms) }">
              {{ testing ? '...' : latencyText(h.latency_ms) }}
            </td>
            <td>
              <span v-if="h.is_current" class="badge badge-current">当前</span>
              <span v-else-if="h.reachable" class="badge badge-ok">可达</span>
              <span v-else-if="h.latency_ms === null" class="badge badge-unknown">未测速</span>
              <span v-else class="badge badge-bad">超时</span>
            </td>
            <td>
              <button
                v-if="!h.is_current"
                class="btn-switch"
                :disabled="switchingHost !== null"
                @click="switchHost(h.host)"
              >
                {{ switchingHost === h.host ? '切换中...' : '使用' }}
              </button>
              <span v-else class="current-mark">✓</span>
              <button
                v-if="!h.is_current"
                class="btn-del"
                :disabled="removingHost !== null"
                title="从候选列表删除"
                @click="removeHost(h.host)"
              >
                {{ removingHost === h.host ? '…' : '删除' }}
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </main>
    </div>
  </PageShell>
</template>

<style scoped>
.layout {
  display: flex;
  flex: 1;
  min-height: 0;
  overflow: hidden;
}
.config-panel {
  width: 280px;
  flex-shrink: 0;
  padding: 22px 18px;
  background: var(--bg-panel);
  backdrop-filter: var(--blur);
  -webkit-backdrop-filter: var(--blur);
  border-right: 1px solid var(--border);
  overflow-y: auto;
}
.config-panel h2 {
  font-size: 16px;
  margin-bottom: 20px;
}
.current-host {
  margin-bottom: 16px;
}
.current-host .label {
  display: block;
  font-size: 12px;
  color: var(--text-dim);
  margin-bottom: 4px;
}
.current-host .host-value {
  font-size: 15px;
  font-weight: 600;
  font-family: monospace;
  color: var(--accent);
}
.btn-test {
  width: 100%;
  padding: 10px;
  background: var(--accent);
  color: var(--on-accent);
  border: none;
  border-radius: var(--radius);
  cursor: pointer;
  font-size: 14px;
  margin-bottom: 16px;
}
.btn-test:hover:not(:disabled) {
  opacity: 0.9;
}
.btn-test:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.hint {
  font-size: 12px;
  color: var(--text-dim);
  line-height: 1.6;
}
.message {
  margin-top: 12px;
  padding: 8px 12px;
  background: color-mix(in srgb, var(--accent) 10%, transparent);
  border-radius: var(--radius);
  font-size: 13px;
  color: var(--accent);
}
.error-banner {
  margin-top: 12px;
  padding: 8px 12px;
  background: color-mix(in srgb, var(--up) 10%, transparent);
  border-radius: var(--radius);
  font-size: 13px;
  color: var(--up);
}
.report-panel {
  flex: 1;
  overflow: auto;
  padding: 22px 18px;
}
.futu-card {
  margin-bottom: 24px;
  padding: 16px;
  background: var(--bg-panel);
  backdrop-filter: var(--blur);
  -webkit-backdrop-filter: var(--blur);
  border: 1px solid var(--border);
  border-radius: var(--radius);
}
.futu-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 12px;
}
.futu-head h2 {
  font-size: 15px;
  margin: 0 0 4px;
}
.futu-head .hint {
  margin: 0;
}
.futu-badge {
  flex-shrink: 0;
  padding: 2px 10px;
  border-radius: var(--radius);
  font-size: 11px;
  color: var(--text-dim);
  background: var(--bg);
}
.futu-badge.is-ok {
  color: var(--down);
  background: color-mix(in srgb, var(--down) 15%, transparent);
}
.futu-badge.is-warn {
  color: var(--accent);
  background: color-mix(in srgb, var(--accent) 10%, transparent);
}
.futu-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 10px 16px;
}
.futu-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: var(--text-dim);
}
.futu-field .add-input {
  width: 100%;
  box-sizing: border-box;
}
.futu-check {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  align-self: end;
  padding-bottom: 8px;
}
.futu-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 12px;
  flex-wrap: wrap;
}
.futu-actions .btn-test {
  width: auto;
  margin-bottom: 0;
  padding: 8px 16px;
}
.futu-message {
  font-size: 13px;
  color: var(--down);
}
.host-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
.host-table th {
  text-align: left;
  padding: 8px 12px;
  border-bottom: 2px solid var(--border);
  color: var(--text-dim);
  font-weight: 500;
  position: sticky;
  top: 0;
  background: var(--bg-panel);
  backdrop-filter: var(--blur);
  -webkit-backdrop-filter: var(--blur);
}
.host-table td {
  padding: 8px 12px;
  border-bottom: 1px solid var(--border);
}
.host-table tr.is-current {
  background: color-mix(in srgb, var(--accent) 5%, transparent);
}
.host-table tr.is-unreachable {
  opacity: 0.5;
}
.host-ip {
  font-family: monospace;
  font-size: 13px;
}
.latency {
  font-weight: 600;
  font-family: monospace;
}
.badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: var(--radius);
  font-size: 11px;
}
.badge-current {
  background: var(--accent);
  color: var(--on-accent);
}
.badge-ok {
  background: color-mix(in srgb, var(--down) 15%, transparent);
  color: var(--down);
}
.badge-unknown {
  background: var(--bg-panel);
  backdrop-filter: var(--blur);
  -webkit-backdrop-filter: var(--blur);
  color: var(--text-dim);
}
.badge-bad {
  background: color-mix(in srgb, var(--up) 10%, transparent);
  color: var(--up);
}
.btn-switch {
  padding: 4px 16px;
  background: transparent;
  border: 1px solid var(--accent);
  color: var(--accent);
  border-radius: var(--radius);
  cursor: pointer;
  font-size: 12px;
}
.btn-switch:hover:not(:disabled) {
  background: var(--accent);
  color: var(--on-accent);
}
.btn-switch:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.btn-del {
  margin-left: 6px;
  padding: 4px 10px;
  background: transparent;
  border: 1px solid var(--border);
  color: var(--text-dim);
  border-radius: var(--radius);
  cursor: pointer;
  font-size: 12px;
}
.btn-del:hover:not(:disabled) {
  border-color: var(--up);
  color: var(--up);
}
.add-box {
  display: flex;
  gap: 6px;
  margin-bottom: 16px;
}
.add-input {
  flex: 1;
  min-width: 0;
  padding: 8px 10px;
  font-size: 12px;
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  color: var(--text);
  outline: none;
}
.add-input:focus {
  border-color: var(--accent);
}
.btn-add {
  padding: 8px 12px;
  background: transparent;
  border: 1px solid var(--accent);
  color: var(--accent);
  border-radius: var(--radius);
  cursor: pointer;
  font-size: 12px;
  white-space: nowrap;
}
.btn-add:hover:not(:disabled) {
  background: var(--accent);
  color: var(--on-accent);
}
.btn-add:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.current-mark {
  color: var(--down);
  font-size: 16px;
}
.empty {
  text-align: center;
  color: var(--text-dim);
  padding: 40px;
}

@media (max-width: 1000px) {
  .layout {
    flex-direction: column;
    overflow-y: auto;
  }
  .config-panel {
    width: 100%;
    overflow: visible;
    padding: var(--sp-3);
    border-right: none;
    border-bottom: 1px solid var(--border);
  }
  .report-panel {
    overflow: visible;
    padding: var(--sp-3);
  }
  .host-table {
    min-width: 560px;
  }
  .host-table th,
  .host-table td {
    white-space: nowrap;
  }
}

@media (max-width: 640px) {
  .config-panel,
  .report-panel {
    padding: 12px;
  }
  .host-table {
    min-width: 520px;
  }
}
</style>
