<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <!-- 监测井管理：批选多口井一起封堵，签发批次封堵联 -->
    <section v-if="meta.batchSeal" class="batch-seal-panel" data-testid="batch-seal-panel">
      <div class="batch-seal-head">
        <div>
          <h3>批次封堵联</h3>
          <p>批选多口监测井启动封堵；同一批的在途样本随凭据一起登记，封堵人与实验室各自知道手里的工作能否继续。</p>
        </div>
        <div class="batch-seal-actions">
          <button class="btn ghost" data-testid="refresh-credentials" type="button" @click="loadCredentials">
            查回封堵凭据
          </button>
          <button
            class="btn primary"
            data-testid="batch-seal"
            type="button"
            :disabled="sealing || !selectedWells.length"
            @click="startBatchSeal"
          >
            {{ sealing ? '办理中…' : `批量封堵（已选 ${selectedWells.length} 口）` }}
          </button>
        </div>
      </div>

      <div class="well-check-list">
        <label
          v-for="row in sealableWells"
          :key="String(row.id)"
          class="well-check"
          :data-testid="`seal-well-${row.id}`"
        >
          <input v-model="selectedWells" type="checkbox" :value="String(row.id)" />
          {{ row['井位编号'] }}
          <small>{{ row['关联地块'] }} · {{ row.status }}</small>
        </label>
        <span v-if="!sealableWells.length" class="empty-state">当前没有可封堵的监测井</span>
      </div>

      <div class="batch-fields">
        <label>
          请求编号
          <input v-model="sealRequestKey" data-testid="seal-request-key" placeholder="同组请求重投沿用原凭据" />
        </label>
        <label>
          办理日期
          <input v-model="sealDate" data-testid="seal-date" placeholder="2026-12-06" />
        </label>
        <label>
          封堵原因
          <input v-model="sealReason" data-testid="seal-reason" placeholder="监测井退役封存" />
        </label>
      </div>

      <div v-if="latestBatch" class="seal-result" data-testid="seal-result">
        <h4>{{ latestBatch.批次编号 }} · {{ latestBatch.井位.join('、') }}</h4>
        <article
          v-for="cred in latestBatch.凭据"
          :key="cred.凭据编号"
          class="credential-card"
          :data-testid="`credential-${cred.凭据编号}`"
        >
          <div class="cred-title">
            <span>{{ cred.井位编号 }} · {{ cred.凭据编号 }}</span>
            <span class="cred-tag">{{ cred.处置结论 }}（实验室：{{ cred.实验室处置 }}）</span>
          </div>
          <ul v-if="cred.在途样本.length" class="cred-samples">
            <li v-for="item in cred.在途样本" :key="item.样品编号 + item.轮次">
              {{ item.样本 }} · {{ item.轮次 }} · {{ item.样品编号 }} —— {{ item.处置 }}
            </li>
          </ul>
          <p v-else class="cred-tag">井内无在途样本，可独立完成封堵</p>
        </article>
      </div>

      <div v-if="credentials.length" class="seal-result" data-testid="credential-list">
        <h4>最近签发的凭据</h4>
        <article
          v-for="cred in credentials"
          :key="cred.凭据编号"
          class="credential-card"
        >
          <div class="cred-title">
            <span>{{ cred.井位编号 }} · {{ cred.凭据编号 }}</span>
            <span class="cred-tag">{{ cred.处置结论 }}</span>
          </div>
          <ul v-if="cred.在途样本.length" class="cred-samples">
            <li v-for="item in cred.在途样本" :key="item.样品编号 + item.轮次">
              {{ item.样本 }} · {{ item.轮次 }} · {{ item.处置 }}
            </li>
          </ul>
        </article>
      </div>
    </section>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in rowActions(row)"
              :key="action.action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action.action}`"
              @click="handleAction(action.action, row)"
            >
              {{ action.label }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="showInspect" class="modal-backdrop" data-testid="sample-inspect-modal">
      <div class="modal">
        <h3>办理送检 · 核对批次封堵联</h3>
        <dl class="dag-detail">
          <dt>关联监测井</dt><dd>{{ inspecting?.['关联监测井'] }}</dd>
          <dt>轮次</dt><dd>{{ inspecting?.['轮次'] ?? '—' }}</dd>
          <dt>检测项目</dt><dd>{{ inspecting?.['检测项目'] }}</dd>
          <dt>样品编号</dt><dd>{{ inspecting?.['样品编号'] ?? '—' }}</dd>
        </dl>
        <article
          v-for="cred in inspectCredentials"
          :key="cred.凭据编号"
          class="credential-card"
          :data-testid="`inspect-credential-${cred.凭据编号}`"
        >
          <div class="cred-title">
            <span>{{ cred.批次编号 }} · {{ cred.凭据编号 }}</span>
            <span class="cred-tag">{{ cred.处置结论 }}</span>
          </div>
          <ul v-if="cred.在途样本.length" class="cred-samples">
            <li v-for="item in cred.在途样本" :key="item.样品编号 + item.轮次">
              {{ item.样本 }} · {{ item.轮次 }} · {{ item.样品编号 }} —— {{ item.处置 }}
            </li>
          </ul>
          <p v-else class="cred-tag">井内无在途样本</p>
        </article>
        <p v-if="!inspectCredentials.length" class="cred-tag">未查到与原采样关联的批次封堵联</p>
        <p v-if="inspectNotice" class="error-text">{{ inspectNotice }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showInspect = false">关闭</button>
          <button
            class="btn ghost"
            data-testid="return-sample"
            type="button"
            :disabled="!inspectCredentials.length"
            @click="handleReturn"
          >
            需要交回外业
          </button>
          <button
            class="btn primary"
            data-testid="confirm-submit"
            type="button"
            @click="confirmSubmit"
          >
            可以送检
          </button>
        </div>
      </div>
    </div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  listSealCredentials,
  moduleMeta,
  returnSample,
  runAction as applyAction,
  sealWells,
  submitSample,
} from '@/api/backend-service'
import type { EntryRow, SealBatch, SealCredential } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const sealing = ref(false)
const selectedWells = ref<string[]>([])
const sealRequestKey = ref('')
const sealDate = ref('')
const sealReason = ref('')
const latestBatch = ref<SealBatch | null>(null)
const credentials = ref<SealCredential[]>([])
const showInspect = ref(false)
const inspecting = ref<EntryRow | null>(null)
const inspectCredentials = ref<SealCredential[]>([])
const inspectNotice = ref('')
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

const sealableWells = computed(() =>
  rows.value.filter((row) => row.status !== '已封堵'),
)

function rowActions(row: EntryRow): { action: string; label: string }[] {
  if (!meta.sampleVerification) {
    return meta.actions.map((action) => ({ action, label: action }))
  }
  return meta.actions.map((action) => {
    if (action === '采样完成') {
      // 办理送检前要先核对与原采样关联的批次封堵联。
      return { action, label: '办理送检（核对凭据）' }
    }
    return { action, label: action }
  })
}

function handleAction(action: string, row: EntryRow) {
  if (meta.sampleVerification && action === '采样完成') {
    void openInspect(row)
    return
  }
  void runAction(action, row)
}

async function loadCredentials() {
  errorMessage.value = ''
  try {
    const payload = await listSealCredentials()
    credentials.value = payload.items.slice(-4).reverse()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '封堵凭据读取失败'
  }
}

async function startBatchSeal() {
  sealing.value = true
  errorMessage.value = ''
  try {
    const requestKey = sealRequestKey.value.trim() || `REQ-${Date.now()}`
    const refs: (string | number)[] = selectedWells.value.map((value) =>
      /^\d+$/.test(value) ? Number(value) : value,
    )
    const result = await sealWells(refs, requestKey, {
      operator: '吴刚',
      batch_date: sealDate.value,
      reason: sealReason.value || undefined,
    })
    if (!result.ok || !result.entry) throw new Error(result.message)
    latestBatch.value = result.entry
    selectedWells.value = []
    sealRequestKey.value = requestKey
    await Promise.all([reload(), loadCredentials()])
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '批量封堵失败'
  } finally {
    sealing.value = false
  }
}

async function openInspect(row: EntryRow) {
  inspecting.value = row
  inspectNotice.value = ''
  inspectCredentials.value = []
  showInspect.value = true
  try {
    const well = String(row['关联监测井'] ?? '')
    const payload = await listSealCredentials(well)
    inspectCredentials.value = payload.items.filter(
      (cred) => cred.处置结论 === '待实验室核对原凭据' || cred.在途样本.some(
        (item) => item.样品编号 && item.样品编号 === String(row['样品编号'] ?? ''),
      ),
    )
  } catch (error) {
    inspectNotice.value = error instanceof Error ? error.message : '凭据核对失败'
  }
}

async function confirmSubmit() {
  if (!inspecting.value) return
  errorMessage.value = ''
  try {
    const result = await submitSample(Number(inspecting.value.id))
    if (!result.ok) throw new Error(result.message)
    inspectNotice.value = result.message
    showInspect.value = false
    await Promise.all([reload(), loadCredentials()])
  } catch (error) {
    inspectNotice.value = error instanceof Error ? error.message : '送检办理失败'
  }
}

async function handleReturn() {
  if (!inspecting.value) return
  errorMessage.value = ''
  try {
    const result = await returnSample(Number(inspecting.value.id), '实验室核对后要求交回外业')
    if (!result.ok) throw new Error(result.message)
    inspectNotice.value = result.message
    showInspect.value = false
    await Promise.all([reload(), loadCredentials()])
  } catch (error) {
    inspectNotice.value = error instanceof Error ? error.message : '交回办理失败'
  }
}

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
