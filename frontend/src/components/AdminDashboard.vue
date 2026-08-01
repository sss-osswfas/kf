<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  Activity,
  BookOpenText,
  Bot,
  FileText,
  Headphones,
  LoaderCircle,
  MessageSquareText,
  Package,
  ReceiptText,
  RefreshCw,
  Search,
  ShieldCheck,
  TicketCheck,
  Trash2,
  Upload,
} from 'lucide-vue-next'
import { api, type AuditEvent, type Citation, type Dashboard, type KnowledgeDocument } from '../services/api'

const dashboard = ref<Dashboard | null>(null)
const documents = ref<KnowledgeDocument[]>([])
const audit = ref<AuditEvent[]>([])
const searchQuery = ref('耳机防水')
const searchResults = ref<Citation[]>([])
const loading = ref(true)
const busy = ref('')
const error = ref('')
const fileInput = ref<HTMLInputElement | null>(null)

const metrics = [
  { key: 'products', label: '模拟商品', icon: Package },
  { key: 'orders', label: '模拟订单', icon: ReceiptText },
  { key: 'conversations', label: '对话会话', icon: MessageSquareText },
  { key: 'refunds', label: '退款申请', icon: RefreshCw },
  { key: 'tickets', label: '售后工单', icon: TicketCheck },
  { key: 'handoffs', label: '人工接管', icon: Headphones },
] as const

onMounted(load)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [dashboardData, documentData, auditData] = await Promise.all([api.dashboard(), api.knowledge(), api.audit()])
    dashboard.value = dashboardData
    documents.value = documentData
    audit.value = auditData
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '管理数据加载失败'
  } finally {
    loading.value = false
  }
}

async function upload(event: Event) {
  const target = event.target as HTMLInputElement
  const file = target.files?.[0]
  if (!file) return
  busy.value = 'upload'
  error.value = ''
  try {
    await api.uploadKnowledge(file)
    documents.value = await api.knowledge()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '上传失败'
  } finally {
    target.value = ''
    busy.value = ''
  }
}

async function removeDocument(document: KnowledgeDocument) {
  if (!window.confirm(`确认删除知识文档“${document.title}”吗？`)) return
  busy.value = document.name
  try {
    await api.deleteKnowledge(document.name)
    documents.value = documents.value.filter((item) => item.name !== document.name)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '删除失败'
  } finally {
    busy.value = ''
  }
}

async function searchKnowledge() {
  if (!searchQuery.value.trim()) return
  busy.value = 'search'
  try {
    searchResults.value = await api.knowledgeSearch(searchQuery.value)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '检索失败'
  } finally {
    busy.value = ''
  }
}

function formatSize(size: number) {
  return size < 1024 ? `${size} B` : `${(size / 1024).toFixed(1)} KB`
}

function formatTime(value: string) {
  return new Intl.DateTimeFormat('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }).format(new Date(value))
}
</script>

<template>
  <section class="admin-workspace">
    <header class="admin-header">
      <div>
        <p>ADMIN CONSOLE</p>
        <h1>运营与验证中心</h1>
        <span>维护知识资料，检查工作流结果与安全审计。</span>
      </div>
      <button class="refresh-button" :disabled="loading" @click="load"><RefreshCw :class="{ spin: loading }" :size="17" /> 刷新</button>
    </header>

    <div v-if="error" class="admin-error"><ShieldCheck :size="17" /> {{ error }}</div>
    <div v-if="loading" class="admin-loading"><LoaderCircle class="spin" :size="23" /> 正在加载管理数据…</div>

    <template v-else>
      <section class="metric-band">
        <article v-for="metric in metrics" :key="metric.key">
          <component :is="metric.icon" :size="18" />
          <div><strong>{{ dashboard?.[metric.key] ?? 0 }}</strong><span>{{ metric.label }}</span></div>
        </article>
      </section>

      <div class="admin-grid">
        <section class="admin-section knowledge-section">
          <div class="admin-section-title">
            <div><BookOpenText :size="18" /><span><strong>知识库</strong><small>{{ documents.length }} 个已索引文档</small></span></div>
            <button class="primary-small" :disabled="busy === 'upload'" @click="fileInput?.click()">
              <LoaderCircle v-if="busy === 'upload'" class="spin" :size="15" /><Upload v-else :size="15" /> 上传文档
            </button>
            <input ref="fileInput" hidden type="file" accept=".pdf,.md,.txt" @change="upload" />
          </div>
          <div class="document-list">
            <article v-for="document in documents" :key="document.name">
              <span class="file-icon"><FileText :size="18" /></span>
              <span><strong>{{ document.title }}</strong><small>{{ document.name }} · {{ formatSize(document.size) }}</small></span>
              <em>{{ document.status }}</em>
              <button title="删除知识文档" :disabled="busy === document.name" @click="removeDocument(document)">
                <LoaderCircle v-if="busy === document.name" class="spin" :size="16" /><Trash2 v-else :size="16" />
              </button>
            </article>
          </div>
          <div class="search-test">
            <div class="search-box"><Search :size="16" /><input v-model="searchQuery" placeholder="输入问题测试知识召回" @keyup.enter="searchKnowledge" /><button @click="searchKnowledge">检索</button></div>
            <div v-if="searchResults.length" class="search-results">
              <article v-for="(result, index) in searchResults" :key="`${result.title}-${index}`">
                <strong>[{{ index + 1 }}] {{ result.title }}</strong><span>{{ result.excerpt }}</span><small>相关度 {{ result.score.toFixed(3) }}</small>
              </article>
            </div>
          </div>
        </section>

        <section class="admin-section audit-section">
          <div class="admin-section-title">
            <div><Activity :size="18" /><span><strong>最近审计事件</strong><small>展示最近 100 条工具与安全轨迹</small></span></div>
          </div>
          <div class="audit-list">
            <article v-for="event in audit.slice(0, 20)" :key="event.id">
              <span class="audit-icon"><ShieldCheck v-if="event.event_type.includes('SECURITY')" :size="16" /><Bot v-else :size="16" /></span>
              <div><strong>{{ event.event_type }}</strong><small>{{ JSON.stringify(event.payload) }}</small></div>
              <time>{{ formatTime(event.created_at) }}</time>
            </article>
            <p v-if="!audit.length" class="empty-audit">进行一次用户对话后，工具和安全事件会显示在这里。</p>
          </div>
        </section>
      </div>
    </template>
  </section>
</template>

<style scoped>
.admin-workspace { grid-column: 2 / -1; height: 100%; overflow-y: auto; background: #f4f6f4; }
.admin-header { min-height: 124px; padding: 28px 34px; display: flex; align-items: center; justify-content: space-between; border-bottom: 1px solid #d9dfdb; background: white; }
.admin-header p { margin: 0 0 6px; color: #116149; font-size: 10px; font-weight: 800; }
.admin-header h1 { margin: 0 0 7px; font-size: 24px; }
.admin-header span { color: #64706b; font-size: 13px; }
.refresh-button, .primary-small { min-height: 36px; display: flex; align-items: center; gap: 7px; border: 1px solid #c9d3ce; border-radius: 5px; background: white; padding: 0 12px; cursor: pointer; }
.refresh-button:hover { background: #f3f6f4; }
.primary-small { color: white; background: #116149; border-color: #116149; }
.metric-band { display: grid; grid-template-columns: repeat(6, 1fr); background: white; border-bottom: 1px solid #d9dfdb; }
.metric-band article { min-height: 92px; padding: 19px; display: flex; align-items: center; gap: 12px; border-right: 1px solid #e1e5e2; }
.metric-band article > svg { color: #116149; }
.metric-band article div { display: grid; gap: 3px; }
.metric-band strong { font-size: 21px; }
.metric-band span { color: #64706b; font-size: 10px; }
.admin-grid { display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(330px, .9fr); gap: 18px; padding: 22px; }
.admin-section { background: white; border: 1px solid #d9dfdb; border-radius: 6px; min-width: 0; }
.admin-section-title { min-height: 68px; padding: 14px 16px; border-bottom: 1px solid #e0e4e1; display: flex; align-items: center; justify-content: space-between; }
.admin-section-title > div { display: flex; align-items: center; gap: 9px; }
.admin-section-title > div > svg { color: #116149; }
.admin-section-title span { display: grid; gap: 3px; }
.admin-section-title strong { font-size: 13px; }
.admin-section-title small { color: #64706b; font-size: 10px; }
.document-list article { min-height: 62px; display: grid; grid-template-columns: 34px minmax(0,1fr) auto 32px; align-items: center; gap: 9px; padding: 9px 14px; border-bottom: 1px solid #edf0ee; }
.file-icon { width: 32px; height: 32px; border-radius: 5px; display: grid; place-items: center; color: #116149; background: #e7f1ed; }
.document-list article > span:nth-child(2) { min-width: 0; display: grid; gap: 4px; }
.document-list strong, .document-list small { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.document-list strong { font-size: 12px; }
.document-list small { color: #64706b; font-size: 9px; }
.document-list em { color: #39735f; font-size: 9px; font-style: normal; }
.document-list button { width: 30px; height: 30px; display: grid; place-items: center; border: 0; border-radius: 4px; color: #8d4b40; background: transparent; cursor: pointer; }
.document-list button:hover { background: #f7e9e6; }
.search-test { padding: 15px; }
.search-box { height: 40px; display: grid; grid-template-columns: 26px 1fr auto; align-items: center; padding-left: 9px; border: 1px solid #cbd4cf; border-radius: 5px; }
.search-box > svg { color: #64706b; }
.search-box input { min-width: 0; height: 100%; border: 0; outline: 0; }
.search-box button { height: 100%; border: 0; border-left: 1px solid #cbd4cf; background: #f3f6f4; padding: 0 14px; cursor: pointer; }
.search-results { margin-top: 10px; border: 1px solid #e0e5e2; }
.search-results article { padding: 10px; display: grid; gap: 5px; border-bottom: 1px solid #e7ebe8; }
.search-results strong { font-size: 10px; }
.search-results span { color: #58645f; font-size: 10px; line-height: 1.6; }
.search-results small { color: #7a8580; font-size: 9px; }
.audit-list { max-height: 590px; overflow-y: auto; }
.audit-list article { min-height: 59px; padding: 10px 13px; display: grid; grid-template-columns: 30px minmax(0,1fr) auto; gap: 8px; align-items: center; border-bottom: 1px solid #edf0ee; }
.audit-icon { width: 28px; height: 28px; display: grid; place-items: center; color: #116149; background: #e8f1ed; border-radius: 5px; }
.audit-list div { min-width: 0; display: grid; gap: 4px; }
.audit-list strong { font-size: 10px; }
.audit-list small { color: #64706b; font-size: 9px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.audit-list time { color: #7a8580; font-size: 9px; }
.empty-audit { padding: 25px; color: #64706b; font-size: 11px; }
.admin-error, .admin-loading { margin: 20px 22px 0; min-height: 46px; display: flex; align-items: center; gap: 9px; padding: 10px 14px; border: 1px solid #dec6c0; background: #fff8f6; color: #964737; font-size: 12px; }
.admin-loading { border-color: #d9dfdb; background: white; color: #64706b; }
.spin { animation: spin .9s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (max-width: 1100px) { .metric-band { grid-template-columns: repeat(3, 1fr); } .admin-grid { grid-template-columns: 1fr; } }
@media (max-width: 760px) { .admin-workspace { grid-column: 1; } .admin-header { padding: 24px 18px 24px 55px; } .admin-header span { display: none; } .admin-header h1 { font-size: 19px; } .metric-band { grid-template-columns: repeat(2, 1fr); } .admin-grid { padding: 12px; } }
</style>
