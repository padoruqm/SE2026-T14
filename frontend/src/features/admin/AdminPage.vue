<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { RouterLink, useRouter } from 'vue-router'

import { useAuth } from '@/features/auth/useAuth'
import ConfirmDialog from '@/features/map/ConfirmDialog.vue'
import { formatBytes } from '@/features/map/format'
import UserAvatar from '@/features/people/UserAvatar.vue'
import { ago } from '@/features/people/usePresence'
import AppIcon from '@/shared/AppIcon.vue'
import { describeApiError } from '@/shared/apiErrors'

import {
  auditLog,
  createAccount,
  deleteAccount,
  endSessions,
  listAccounts,
  listAssets,
  serverInfo,
  updateAccount,
  type Account,
  type AccountRole,
  type Asset,
  type AuditEntry,
  type ServerInfo,
} from './api'
import { useActing } from './useActing'

/** Administration: accounts (and acting as one), the server's load and storage, the log. */
const auth = useAuth()
const acting = useActing()
const tab = ref<'accounts' | 'server' | 'assets' | 'activity'>('accounts')
const TABS = { accounts: 'Accounts', server: 'Server', assets: 'Assets', activity: 'Activity log' }

// Back to the page the admin came from (the map when the page was opened directly).
const router = useRouter()
function back(): void {
  if (window.history.state?.back) router.back()
  else void router.push('/')
}
const error = ref<string | null>(null)
const notice = ref<string | null>(null)

// ---- accounts ----
const accounts = ref<Account[]>([])
async function loadAccounts(): Promise<void> {
  try {
    accounts.value = await listAccounts()
  } catch (caught) {
    error.value = describeApiError(caught)
  }
}
const me = computed(() => auth.impersonator.value?.username ?? auth.user.value?.username)
const draft = reactive({ username: '', role: 'viewer' as AccountRole, password: '' })
const busy = ref(false)
async function run(action: () => Promise<unknown>, done?: string): Promise<boolean> {
  busy.value = true
  error.value = null
  notice.value = null
  try {
    await action()
    if (done) notice.value = done
    await loadAccounts()
    return true
  } catch (caught) {
    error.value = describeApiError(caught)
    return false
  } finally {
    busy.value = false
  }
}
async function create(): Promise<void> {
  const { username, role, password } = draft
  if (
    await run(
      () => createAccount({ username: username.trim(), role, password }),
      `Account ${username} created.`,
    )
  ) {
    draft.username = ''
    draft.password = ''
  }
}
const setRole = (account: Account, role: AccountRole) =>
  run(() => updateAccount(account.id, { role }), `${account.username} is now ${role}.`)
const setDisabled = (account: Account, disabled: boolean) =>
  run(
    () => updateAccount(account.id, { disabled }),
    `${account.username} ${disabled ? 'disabled (signed out)' : 'enabled'}.`,
  )
const signOut = (account: Account) =>
  run(() => endSessions(account.id), `${account.username} signed out everywhere.`)

const passwordFor = ref<Account | null>(null)
const newPassword = ref('')
async function resetPassword(): Promise<void> {
  const account = passwordFor.value
  if (!account || !newPassword.value) return
  if (
    await run(
      () => updateAccount(account.id, { password: newPassword.value }),
      `New password set for ${account.username}.`,
    )
  ) {
    passwordFor.value = null
    newPassword.value = ''
  }
}
const deleting = ref<Account | null>(null)
const deleteError = ref<string | null>(null)
async function confirmDelete(): Promise<void> {
  const account = deleting.value
  if (!account) return
  busy.value = true
  deleteError.value = null
  try {
    await deleteAccount(account.id)
    deleting.value = null
    notice.value = `Account ${account.username} deleted.`
    await loadAccounts()
  } catch (caught) {
    deleteError.value = describeApiError(caught)
  } finally {
    busy.value = false
  }
}
async function actAs(account: Account): Promise<void> {
  error.value = null
  try {
    await acting.start(account.username)
  } catch (caught) {
    error.value = describeApiError(caught)
  }
}

// ---- server ----
const server = ref<ServerInfo | null>(null)
async function loadServer(): Promise<void> {
  try {
    server.value = await serverInfo()
  } catch (caught) {
    error.value = describeApiError(caught)
  }
}
const memoryUsed = computed(() => {
  const s = server.value
  if (!s?.memoryTotalBytes || s.memoryAvailableBytes == null) return null
  return s.memoryTotalBytes - s.memoryAvailableBytes
})
const pct = (part: number, whole: number) => (whole ? Math.min(100, (part / whole) * 100) : 0)
const storageMax = computed(() =>
  Math.max(1, ...(server.value?.storage.map((s) => s.bytes) ?? [1])),
)
function uptime(seconds: number): string {
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  return h ? `${h} h ${m} min` : `${m} min`
}

// ---- assets ----
const assets = ref<Asset[] | null>(null)
const assetFilter = reactive({ kind: '', q: '' })
async function loadAssets(): Promise<void> {
  try {
    assets.value = await listAssets()
  } catch (caught) {
    error.value = describeApiError(caught)
  }
}
const ASSET_KINDS = ['tile', 'site', 'export', 'point cloud', 'other'] as const
const shownAssets = computed(() => {
  const q = assetFilter.q.trim().toLowerCase()
  return (assets.value ?? [])
    .filter((a) => !assetFilter.kind || a.kind === assetFilter.kind)
    .filter(
      (a) =>
        !q ||
        [a.name, a.projectName, a.detail, a.status, a.id].some((v) => v?.toLowerCase().includes(q)),
    )
    .sort((a, b) => b.sizeBytes - a.sizeBytes)
})
const assetTotals = computed(() =>
  ASSET_KINDS.map((kind) => {
    const of = (assets.value ?? []).filter((a) => a.kind === kind)
    return { kind, count: of.length, bytes: of.reduce((sum, a) => sum + a.sizeBytes, 0) }
  }).filter((total) => total.count),
)
const flagged = (a: Asset) => a.status === 'missing' || a.status === 'unreferenced'

// ---- activity ----
const entries = ref<AuditEntry[]>([])
const filter = reactive({ user: '', q: '', failed: false })
async function loadAudit(): Promise<void> {
  try {
    entries.value = await auditLog({
      user: filter.user || undefined,
      q: filter.q || undefined,
      failed: filter.failed,
    })
  } catch (caught) {
    error.value = describeApiError(caught)
  }
}
let filterTimer: ReturnType<typeof setTimeout> | undefined
watch(filter, () => {
  clearTimeout(filterTimer)
  filterTimer = setTimeout(() => void loadAudit(), 300)
})
const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { dateStyle: 'short', timeStyle: 'medium' })

// Each tab refreshes itself while shown (the server every 5 s, the rest every 15 s).
let timer: ReturnType<typeof setInterval> | undefined
function refreshTab(): void {
  if (tab.value === 'accounts') void loadAccounts()
  else if (tab.value === 'server') void loadServer()
  else if (tab.value === 'assets') void loadAssets()
  else void loadAudit()
}
watch(tab, () => {
  refreshTab()
  clearInterval(timer)
  timer = setInterval(refreshTab, tab.value === 'server' ? 5000 : 15000)
})
onMounted(() => {
  refreshTab()
  timer = setInterval(refreshTab, 15000)
})
onBeforeUnmount(() => {
  clearInterval(timer)
  clearTimeout(filterTimer)
})
</script>

<template>
  <section class="admin-page">
    <p v-if="!auth.isAdmin.value" class="denied">Only admins can open this page.</p>
    <template v-else>
      <header class="head">
        <div class="title">
          <button type="button" class="back" @click="back"><AppIcon name="back" /> Back</button>
          <h1><AppIcon name="lock" :size="20" /> Admin</h1>
        </div>
        <div class="tabs" role="tablist">
          <button
            v-for="(label, item) in TABS"
            :key="item"
            type="button"
            role="tab"
            :aria-selected="tab === item"
            @click="tab = item"
          >
            {{ label }}
          </button>
        </div>
      </header>
      <p v-if="auth.impersonator.value" class="warn">
        You are acting as {{ auth.user.value?.username }}. Stop acting (red bar) to manage accounts
        as yourself.
      </p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-if="notice" class="ok" role="status">{{ notice }}</p>

      <!-- Accounts -->
      <div v-if="tab === 'accounts'" class="pane">
        <form class="new" @submit.prevent="create">
          <h2>New account</h2>
          <input v-model="draft.username" placeholder="Username" maxlength="40" required />
          <select v-model="draft.role">
            <option value="viewer">viewer</option>
            <option value="editor">editor</option>
          </select>
          <input v-model="draft.password" type="text" placeholder="Password" required />
          <button
            type="submit"
            class="primary"
            :disabled="busy || !draft.username || !draft.password"
          >
            <AppIcon name="plus" /> Create
          </button>
        </form>

        <table class="table">
          <thead>
            <tr>
              <th>Account</th>
              <th>Role</th>
              <th>Status</th>
              <th>Made</th>
              <th />
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="account in accounts"
              :key="account.id"
              :class="{ disabled: account.disabled }"
            >
              <td>
                <span class="who">
                  <UserAvatar :name="account.username" :role="account.role" :size="26" />
                  <strong>{{ account.username }}</strong>
                  <small v-if="account.username === me">(you)</small>
                </span>
              </td>
              <td>
                <select
                  :value="account.role"
                  :disabled="busy || account.username === me"
                  :aria-label="`Role of ${account.username}`"
                  @change="
                    setRole(account, ($event.target as HTMLSelectElement).value as AccountRole)
                  "
                >
                  <option value="viewer">viewer</option>
                  <option value="editor">editor</option>
                  <!-- One admin account: nobody else can become one. -->
                  <option v-if="account.role === 'admin'" value="admin">admin</option>
                </select>
              </td>
              <td class="status">
                <span v-if="account.disabled" class="tag off">disabled</span>
                <span v-else-if="account.online" class="tag on">online</span>
                <span v-else class="muted"
                  >seen {{ account.lastSeenAt ? ago(account.lastSeenAt) : 'never' }}</span
                >
                <small v-if="account.sessions" class="muted">
                  · {{ account.sessions }} session</small
                >
                <small v-if="account.editing" class="editing">
                  · editing {{ account.editing }}</small
                >
              </td>
              <td class="muted">{{ account.contributions }} items</td>
              <td class="actions">
                <button
                  type="button"
                  :disabled="busy || account.username === me || account.disabled"
                  title="Use the app as this account; every change is logged as you acting as it"
                  @click="actAs(account)"
                >
                  <AppIcon name="eye" /> Act as
                </button>
                <button type="button" :disabled="busy" @click="passwordFor = account">
                  <AppIcon name="lock" /> Password
                </button>
                <button
                  type="button"
                  :disabled="busy || !account.sessions || account.username === me"
                  @click="signOut(account)"
                >
                  <AppIcon name="logout" /> Sign out
                </button>
                <button
                  type="button"
                  :disabled="busy || account.username === me"
                  @click="setDisabled(account, !account.disabled)"
                >
                  {{ account.disabled ? 'Enable' : 'Disable' }}
                </button>
                <button
                  type="button"
                  class="danger"
                  :disabled="busy || account.username === me"
                  :title="
                    account.contributions
                      ? 'Accounts that made content can only be disabled'
                      : 'Delete'
                  "
                  @click="deleting = account"
                >
                  <AppIcon name="trash" />
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Server -->
      <div v-else-if="tab === 'server'" class="pane server">
        <p v-if="!server" class="muted">Loading…</p>
        <template v-else>
          <div class="cards">
            <div class="card">
              <h3>CPU</h3>
              <p class="big">{{ server.load[0]?.toFixed(2) ?? '-' }}</p>
              <p class="muted">
                load (1 min) on {{ server.cpuCount }} cores · 5 min
                {{ server.load[1]?.toFixed(2) }} · 15 min {{ server.load[2]?.toFixed(2) }}
              </p>
              <div class="bar">
                <span :style="{ width: `${pct(server.load[0] ?? 0, server.cpuCount)}%` }" />
              </div>
            </div>
            <div class="card">
              <h3>Memory</h3>
              <p class="big">{{ memoryUsed !== null ? formatBytes(memoryUsed) : '-' }}</p>
              <p class="muted">
                used of {{ server.memoryTotalBytes ? formatBytes(server.memoryTotalBytes) : '-' }} ·
                API process
                {{ server.processMemoryBytes ? formatBytes(server.processMemoryBytes) : '-' }}
              </p>
              <div class="bar">
                <span
                  :style="{ width: `${pct(memoryUsed ?? 0, server.memoryTotalBytes ?? 1)}%` }"
                />
              </div>
            </div>
            <div class="card">
              <h3>Disk</h3>
              <p class="big">{{ formatBytes(server.disk.freeBytes) }}</p>
              <p class="muted">free of {{ formatBytes(server.disk.totalBytes) }}</p>
              <div class="bar">
                <span
                  :style="{ width: `${pct(server.disk.usedBytes, server.disk.totalBytes)}%` }"
                />
              </div>
            </div>
            <div class="card">
              <h3>API</h3>
              <p class="big">{{ uptime(server.uptimeSeconds) }}</p>
              <p class="muted">
                since the last start · {{ server.jobs.length }} jobs running or waiting
              </p>
            </div>
          </div>
          <h2>Storage by project</h2>
          <ul class="storage">
            <li v-for="item in server.storage" :key="item.name">
              <span class="name">{{ item.name }}</span>
              <span class="bar"
                ><span :style="{ width: `${pct(item.bytes, storageMax)}%` }"
              /></span>
              <span class="size">{{ formatBytes(item.bytes) }}</span>
            </li>
          </ul>
          <h2>Jobs</h2>
          <p v-if="!server.jobs.length" class="muted">No build or export is running.</p>
          <table v-else class="table">
            <thead>
              <tr>
                <th>Type</th>
                <th>Of</th>
                <th>State</th>
                <th>Progress</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="job in server.jobs" :key="job.id">
                <td>{{ job.type }}</td>
                <td class="mono">{{ job.target }}</td>
                <td>{{ job.state }}</td>
                <td>{{ job.progress !== null ? `${job.progress}%` : '-' }}</td>
              </tr>
            </tbody>
          </table>
        </template>
      </div>

      <!-- Assets -->
      <div v-else-if="tab === 'assets'" class="pane">
        <p v-if="!assets" class="muted">Loading…</p>
        <template v-else>
          <ul class="asset-totals">
            <li v-for="total in assetTotals" :key="total.kind">
              <strong>{{ total.count }}</strong> {{ total.kind
              }}{{ total.count === 1 ? '' : 's' }} · {{ formatBytes(total.bytes) }}
            </li>
          </ul>
          <div class="filters">
            <select v-model="assetFilter.kind" aria-label="Kind">
              <option value="">Every kind</option>
              <option v-for="kind in ASSET_KINDS" :key="kind" :value="kind">{{ kind }}</option>
            </select>
            <input v-model="assetFilter.q" placeholder="Name, project or note contains…" />
            <span class="muted">{{ shownAssets.length }} shown, biggest first</span>
          </div>
          <table class="table assets">
            <thead>
              <tr>
                <th>Kind</th>
                <th>Name</th>
                <th>Project</th>
                <th>Size</th>
                <th>State</th>
                <th>Made</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="a in shownAssets"
                :key="`${a.kind}:${a.id}`"
                :class="{ flagged: flagged(a) }"
              >
                <td>{{ a.kind }}</td>
                <td class="asset-name">
                  <RouterLink v-if="a.link" :to="a.link">{{ a.name }}</RouterLink>
                  <span v-else>{{ a.name }}</span>
                  <small v-if="a.detail" class="muted">{{ a.detail }}</small>
                </td>
                <td>{{ a.projectName ?? '—' }}</td>
                <td class="num">
                  {{ formatBytes(a.sizeBytes) }}
                  <small v-if="a.files > 1" class="muted">{{ a.files }} files</small>
                </td>
                <td>
                  <span v-if="a.status" class="tag" :class="flagged(a) ? 'off' : 'on'">{{
                    a.status
                  }}</span>
                </td>
                <td class="muted">
                  {{ a.createdAt ? when(a.createdAt) : '' }}
                  <template v-if="a.createdBy"> by {{ a.createdBy }}</template>
                </td>
              </tr>
            </tbody>
          </table>
        </template>
      </div>

      <!-- Activity -->
      <div v-else class="pane">
        <div class="filters">
          <input v-model="filter.user" placeholder="Account" />
          <input v-model="filter.q" placeholder="Action or name contains…" />
          <label><input v-model="filter.failed" type="checkbox" /> Refused only</label>
        </div>
        <table class="table log">
          <thead>
            <tr>
              <th>When</th>
              <th>Who</th>
              <th>Did</th>
              <th>On</th>
              <th>Result</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="entry in entries" :key="entry.id" :class="{ refused: entry.status >= 400 }">
              <td class="mono">{{ when(entry.at) }}</td>
              <td>
                <strong>{{ entry.actor ?? '?' }}</strong>
                <span v-if="entry.actingAs" class="as"> as {{ entry.actingAs }}</span>
              </td>
              <td>{{ entry.action }}</td>
              <td>
                {{ entry.targetName ?? entry.targetId ?? '' }}
                <small
                  v-if="entry.projectName && entry.targetType !== 'project'"
                  class="muted in-project"
                  >in {{ entry.projectName }}</small
                >
                <small v-if="entry.detail" class="muted detail">{{ entry.detail }}</small>
              </td>
              <td>
                <span class="tag" :class="entry.status >= 400 ? 'off' : 'on'">{{
                  entry.status >= 400 ? `refused ${entry.status}` : 'done'
                }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <ConfirmDialog
        v-if="passwordFor"
        :title="`New password for ${passwordFor.username}`"
        confirm-label="Set password"
        :busy="busy"
        @confirm="resetPassword"
        @close="passwordFor = null"
      >
        <input v-model="newPassword" type="text" placeholder="New password" class="password" />
        <p class="muted">Their sessions end; they sign in again with it.</p>
      </ConfirmDialog>
      <ConfirmDialog
        v-if="deleting"
        :title="`Delete ${deleting.username}`"
        confirm-label="Delete account"
        :busy="busy"
        :error="deleteError"
        @confirm="confirmDelete"
        @close="deleting = null"
      >
        Delete the account {{ deleting.username }}? An account that made projects, sites, exports or
        annotations cannot be deleted; disable it instead.
      </ConfirmDialog>
    </template>
  </section>
</template>

<style scoped>
.admin-page {
  max-width: 72rem;
  margin: 0 auto;
  padding: var(--space-4);
  display: grid;
  gap: var(--space-3);
}
.head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
}
.title {
  display: flex;
  align-items: center;
  gap: var(--space-3);
}
.asset-totals {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2) var(--space-4);
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: var(--text-sm);
}
.asset-name small,
.num small {
  display: block;
}
.asset-name {
  overflow-wrap: anywhere;
}
.num {
  white-space: nowrap;
}
.assets tr.flagged td {
  background: rgb(227 179 65 / 8%);
}
.head h1 {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin: 0;
  font-size: var(--text-xl, 1.4rem);
}
.tabs {
  display: flex;
  gap: var(--space-1);
}
.tabs button[aria-selected='true'] {
  border-color: var(--color-accent);
  color: var(--color-accent);
}
.pane {
  display: grid;
  gap: var(--space-3);
}
h2 {
  margin: var(--space-2) 0 0;
  font-size: var(--text-xs);
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--color-text-muted);
}
.new {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-3);
  border: 1px solid var(--color-border);
  border-radius: var(--radius);
}
.new h2 {
  margin: 0 var(--space-2) 0 0;
}
.table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--text-sm);
}
.table th {
  text-align: left;
  font-weight: 600;
  color: var(--color-text-muted);
  padding: var(--space-1) var(--space-2);
}
.table td {
  padding: var(--space-2);
  border-top: 1px solid var(--color-border);
  vertical-align: middle;
}
.table tbody tr:nth-child(even) td {
  background: var(--color-row-alt);
}
tr.disabled td {
  opacity: 0.55;
}
.who {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}
.actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: var(--space-1);
}
.actions button {
  min-height: 1.75rem;
  padding: 0 var(--space-2);
  font-size: var(--text-sm);
}
.tag {
  padding: 0 6px;
  border-radius: 999px;
  font-size: var(--text-xs);
  font-weight: 600;
}
.tag.on {
  background: rgb(34 197 94 / 20%);
  color: #4ade80;
}
.tag.off {
  background: rgb(239 68 68 / 20%);
  color: #f87171;
}
.editing {
  color: var(--color-warning);
}
.muted {
  color: var(--color-text-muted);
}
.mono {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
}
.error {
  color: var(--color-danger);
}
.ok {
  color: var(--color-success, #4ade80);
}
.warn,
.denied {
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--color-warning);
  border-radius: var(--radius);
}
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(14rem, 1fr));
  gap: var(--space-3);
}
.card {
  display: grid;
  gap: var(--space-1);
  padding: var(--space-3);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-lg);
  background: var(--color-surface);
}
.card h3 {
  margin: 0;
  font-size: var(--text-xs);
  text-transform: uppercase;
  color: var(--color-text-muted);
}
.card p {
  margin: 0;
}
.big {
  font-size: 1.6rem;
  font-weight: 700;
}
.bar {
  display: block;
  height: 8px;
  border-radius: 4px;
  background: var(--color-surface-raised);
  overflow: hidden;
}
.bar > span {
  display: block;
  height: 100%;
  background: var(--color-accent);
}
.storage {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: var(--space-1);
}
.storage li {
  display: grid;
  grid-template-columns: minmax(10rem, 22rem) 1fr 6rem;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-1) var(--space-2);
  font-size: var(--text-sm);
}
.storage li:nth-child(even) {
  background: var(--color-row-alt);
}
.storage .name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.storage .size {
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}
.log tr.refused td {
  color: #fca5a5;
}
.as {
  color: #fb923c;
  font-weight: 600;
}
.detail {
  display: block;
  font-family: var(--font-mono);
  font-size: 11px;
  overflow-wrap: anywhere;
}
.password {
  width: 100%;
  margin-bottom: var(--space-2);
}
</style>
