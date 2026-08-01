<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  Bot,
  CheckCircle2,
  CircleUserRound,
  Clock3,
  Headphones,
  Inbox,
  LoaderCircle,
  MessageSquareText,
  RefreshCw,
  Send,
  UserRoundCheck,
} from 'lucide-vue-next'
import { api, type AdminConversation, type Message } from '../services/api'

type ConversationFilter = 'all' | 'waiting' | 'human' | 'ai'

const conversations = ref<AdminConversation[]>([])
const activeConversation = ref<AdminConversation | null>(null)
const messages = ref<Message[]>([])
const filter = ref<ConversationFilter>('all')
const input = ref('')
const loading = ref(true)
const loadingMessages = ref(false)
const busy = ref('')
const error = ref('')
const messageList = ref<HTMLElement | null>(null)
let poller: number | undefined

const filters: Array<{ key: ConversationFilter; label: string }> = [
  { key: 'all', label: '全部' },
  { key: 'waiting', label: '等待人工' },
  { key: 'human', label: '人工处理中' },
  { key: 'ai', label: 'AI 服务中' },
]

const filteredConversations = computed(() => conversations.value.filter((conversation) => {
  if (filter.value === 'waiting') return conversation.handoff_status === 'WAITING'
  if (filter.value === 'human') return conversation.status === 'HUMAN' && conversation.handoff_status === 'ASSIGNED'
  if (filter.value === 'ai') return conversation.status !== 'HUMAN'
  return true
}))

const canSend = computed(() => (
  activeConversation.value?.status === 'HUMAN' && activeConversation.value?.handoff_status === 'ASSIGNED'
))

onMounted(async () => {
  await loadConversations(true)
  poller = window.setInterval(refresh, 5000)
})

onBeforeUnmount(() => window.clearInterval(poller))

async function loadConversations(selectFirst = false) {
  loading.value = selectFirst
  error.value = ''
  try {
    const rows = await api.adminConversations()
    conversations.value = rows
    if (activeConversation.value) {
      activeConversation.value = rows.find((item) => item.id === activeConversation.value?.id) || null
    }
    if ((selectFirst || !activeConversation.value) && rows.length) await selectConversation(rows[0])
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '会话列表加载失败'
  } finally {
    loading.value = false
  }
}

async function selectConversation(conversation: AdminConversation) {
  activeConversation.value = conversation
  loadingMessages.value = true
  error.value = ''
  try {
    messages.value = await api.adminMessages(conversation.id)
    await scrollBottom()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '聊天记录加载失败'
  } finally {
    loadingMessages.value = false
  }
}

async function claimConversation() {
  if (!activeConversation.value || busy.value) return
  busy.value = 'claim'
  error.value = ''
  try {
    const updated = await api.claimConversation(activeConversation.value.id)
    updateConversation(updated)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '接管会话失败'
  } finally {
    busy.value = ''
  }
}

async function releaseConversation() {
  if (!activeConversation.value || busy.value) return
  busy.value = 'release'
  error.value = ''
  try {
    const updated = await api.releaseConversation(activeConversation.value.id)
    updateConversation(updated)
    input.value = ''
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '结束接管失败'
  } finally {
    busy.value = ''
  }
}

async function sendMessage() {
  const content = input.value.trim()
  if (!content || !activeConversation.value || !canSend.value || busy.value) return
  busy.value = 'send'
  error.value = ''
  try {
    const message = await api.adminSendMessage(activeConversation.value.id, content)
    messages.value.push(message)
    input.value = ''
    await scrollBottom()
    await loadConversations()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '人工消息发送失败'
  } finally {
    busy.value = ''
  }
}

function handleKeydown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    sendMessage()
  }
}

async function refresh() {
  if (busy.value || loadingMessages.value) return
  try {
    const currentId = activeConversation.value?.id
    const rows = await api.adminConversations()
    conversations.value = rows
    activeConversation.value = rows.find((item) => item.id === currentId) || null
    if (!activeConversation.value) return
    const nextMessages = await api.adminMessages(activeConversation.value.id)
    const currentLatest = messages.value[messages.value.length - 1]?.id
    const nextLatest = nextMessages[nextMessages.length - 1]?.id
    if (messages.value.length !== nextMessages.length || currentLatest !== nextLatest) {
      messages.value = nextMessages
      await scrollBottom()
    }
  } catch {
    // 轮询失败时保留当前界面，手动刷新仍会显示错误。
  }
}

function updateConversation(updated: AdminConversation) {
  const index = conversations.value.findIndex((item) => item.id === updated.id)
  if (index >= 0) conversations.value[index] = updated
  activeConversation.value = updated
}

function senderName(message: Message) {
  if (message.role === 'user') return activeConversation.value?.user_display_name || '用户'
  return message.metadata_json?.sender_name || 'AI 客服'
}

function statusLabel(conversation: AdminConversation) {
  if (conversation.status === 'HUMAN' && conversation.handoff_status === 'ASSIGNED') return '人工处理中'
  if (conversation.handoff_status === 'WAITING') return '等待人工'
  return 'AI 服务中'
}

function statusClass(conversation: AdminConversation) {
  if (conversation.status === 'HUMAN' && conversation.handoff_status === 'ASSIGNED') return 'human'
  if (conversation.handoff_status === 'WAITING') return 'waiting'
  return 'ai'
}

function formatTime(value: string | null) {
  if (!value) return ''
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(value))
}

async function scrollBottom() {
  await nextTick()
  if (messageList.value) messageList.value.scrollTop = messageList.value.scrollHeight
}
</script>

<template>
  <section class="admin-conversation-workspace">
    <aside class="inbox-panel">
      <header class="inbox-header">
        <div><p>INBOX</p><h1>用户会话</h1></div>
        <button title="刷新会话" :disabled="loading" @click="loadConversations()"><RefreshCw :class="{ spin: loading }" :size="17" /></button>
      </header>
      <div class="filter-tabs">
        <button v-for="item in filters" :key="item.key" :class="{ active: filter === item.key }" @click="filter = item.key">{{ item.label }}</button>
      </div>
      <div class="inbox-list">
        <div v-if="loading" class="panel-state"><LoaderCircle class="spin" :size="20" /> 正在加载会话…</div>
        <button
          v-for="conversation in filteredConversations"
          :key="conversation.id"
          class="inbox-item"
          :class="{ active: activeConversation?.id === conversation.id }"
          @click="selectConversation(conversation)"
        >
          <span class="customer-avatar">{{ conversation.user_display_name.slice(0, 1) }}</span>
          <span class="inbox-copy">
            <span class="inbox-line"><strong>{{ conversation.user_display_name }}</strong><time>{{ formatTime(conversation.last_message_at) }}</time></span>
            <span class="conversation-title">{{ conversation.title }}</span>
            <small>{{ conversation.last_message }}</small>
          </span>
          <em :class="statusClass(conversation)">{{ statusLabel(conversation) }}</em>
        </button>
        <div v-if="!loading && !filteredConversations.length" class="panel-state"><Inbox :size="21" /> 当前分类没有会话</div>
      </div>
    </aside>

    <section class="agent-chat-panel">
      <template v-if="activeConversation">
        <header class="agent-chat-header">
          <div class="customer-heading">
            <span class="customer-avatar large">{{ activeConversation.user_display_name.slice(0, 1) }}</span>
            <span><strong>{{ activeConversation.user_display_name }}</strong><small>{{ activeConversation.user_username }} · {{ activeConversation.title }}</small></span>
          </div>
          <div class="conversation-actions">
            <span class="current-status" :class="statusClass(activeConversation)">{{ statusLabel(activeConversation) }}</span>
            <button v-if="canSend" class="release-button" :disabled="!!busy" @click="releaseConversation">
              <CheckCircle2 :size="16" /> 结束接管
            </button>
            <button v-else class="claim-button" :disabled="!!busy" @click="claimConversation">
              <UserRoundCheck :size="16" /> 接管会话
            </button>
          </div>
        </header>

        <div ref="messageList" class="agent-message-list">
          <div v-if="loadingMessages" class="panel-state fill"><LoaderCircle class="spin" :size="21" /> 正在加载聊天记录…</div>
          <article v-for="message in messages" v-else :key="message.id" class="agent-message" :class="message.role">
            <span class="message-icon">
              <CircleUserRound v-if="message.role === 'user'" :size="18" />
              <Headphones v-else-if="message.metadata_json?.sender_type === 'human'" :size="18" />
              <Bot v-else :size="18" />
            </span>
            <div>
              <header><strong>{{ senderName(message) }}</strong><em v-if="message.metadata_json?.sender_type === 'human'">人工</em><time>{{ formatTime(message.created_at) }}</time></header>
              <p v-if="message.content">{{ message.content }}</p>
              <figure v-if="message.metadata_json?.attachment">
                <img :src="message.metadata_json.attachment.data_url" :alt="message.metadata_json.attachment.name" />
                <figcaption>{{ message.metadata_json.attachment.name }}</figcaption>
              </figure>
            </div>
          </article>
          <div v-if="!loadingMessages && !messages.length" class="panel-state fill"><MessageSquareText :size="22" /> 该会话还没有消息</div>
        </div>

        <footer class="agent-composer-area">
          <p v-if="error" class="agent-error">{{ error }}</p>
          <div v-if="!canSend" class="claim-hint"><Clock3 :size="16" /> 发送人工消息前，请先接管该会话。</div>
          <div class="agent-composer" :class="{ disabled: !canSend }">
            <textarea
              v-model="input"
              rows="2"
              maxlength="4000"
              :disabled="!canSend || !!busy"
              :placeholder="canSend ? '输入人工回复，Enter 发送，Shift + Enter 换行' : '接管后可发送人工回复'"
              @keydown="handleKeydown"
            />
            <button title="发送人工回复" :disabled="!canSend || !input.trim() || !!busy" @click="sendMessage">
              <LoaderCircle v-if="busy === 'send'" class="spin" :size="18" /><Send v-else :size="18" />
            </button>
          </div>
        </footer>
      </template>
      <div v-else class="empty-conversation"><Inbox :size="30" /><h2>选择一条用户会话</h2><p>查看聊天记录后，可以接管并发送人工回复。</p></div>
    </section>
  </section>
</template>

<style scoped>
.admin-conversation-workspace { grid-column: 2 / -1; min-width: 0; min-height: 0; height: 100%; overflow: hidden; display: grid; grid-template-columns: minmax(300px, 360px) minmax(0, 1fr); background: #f4f6f4; }
.inbox-panel, .agent-chat-panel { min-width: 0; min-height: 0; height: 100%; overflow: hidden; }
.inbox-panel { display: grid; grid-template-rows: 78px auto minmax(0, 1fr); border-right: 1px solid #d9dfdb; background: white; }
.inbox-header { padding: 0 16px 0 20px; display: flex; align-items: center; justify-content: space-between; border-bottom: 1px solid #e2e6e3; }
.inbox-header p { margin: 0 0 4px; color: #116149; font-size: 9px; font-weight: 800; }
.inbox-header h1 { margin: 0; font-size: 18px; }
.inbox-header button { width: 34px; height: 34px; display: grid; place-items: center; border: 1px solid #d4dbd7; border-radius: 5px; background: white; color: #52615b; cursor: pointer; }
.filter-tabs { padding: 10px 12px; display: grid; grid-template-columns: repeat(2, 1fr); gap: 5px; border-bottom: 1px solid #e5e8e6; }
.filter-tabs button { min-height: 30px; border: 1px solid transparent; border-radius: 4px; background: #f1f4f2; color: #56635e; font-size: 10px; cursor: pointer; }
.filter-tabs button.active { border-color: #9cb9ae; background: #e4efea; color: #0d5942; font-weight: 700; }
.inbox-list { min-height: 0; overflow-y: auto; overscroll-behavior: contain; scrollbar-gutter: stable; }
.inbox-item { position: relative; width: 100%; min-height: 104px; display: grid; grid-template-columns: 38px minmax(0, 1fr); gap: 10px; padding: 14px 14px; border: 0; border-bottom: 1px solid #e7eae8; background: white; text-align: left; cursor: pointer; }
.inbox-item:hover { background: #f6f8f6; }
.inbox-item.active { background: #edf4f1; box-shadow: inset 3px 0 #116149; }
.customer-avatar { width: 36px; height: 36px; flex: 0 0 auto; display: grid; place-items: center; border-radius: 50%; background: #e2ece7; color: #116149; font-size: 12px; font-weight: 800; }
.customer-avatar.large { width: 40px; height: 40px; }
.inbox-copy { min-width: 0; display: grid; align-content: start; gap: 4px; }
.inbox-line { display: flex; justify-content: space-between; gap: 8px; }
.inbox-line strong { min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; font-size: 12px; }
.inbox-line time { flex: 0 0 auto; color: #89928e; font-size: 9px; }
.conversation-title { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; color: #3b4843; font-size: 11px; }
.inbox-copy small { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; color: #75807b; font-size: 10px; }
.inbox-item > em { position: absolute; left: 62px; bottom: 10px; padding: 3px 6px; border-radius: 3px; font-size: 8px; font-style: normal; }
.waiting { color: #775a0a; background: #f7edc8; }
.human { color: #125a44; background: #dceee7; }
.ai { color: #58645f; background: #e9edeb; }
.panel-state { min-height: 100px; display: flex; align-items: center; justify-content: center; gap: 8px; color: #75807b; font-size: 11px; }
.panel-state.fill { min-height: 100%; }
.agent-chat-panel { display: grid; grid-template-rows: 78px minmax(0, 1fr) auto; background: #fafbfa; }
.agent-chat-header { min-width: 0; display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 0 24px; border-bottom: 1px solid #d9dfdb; background: white; }
.customer-heading { min-width: 0; display: flex; align-items: center; gap: 11px; }
.customer-heading > span:last-child { min-width: 0; display: grid; gap: 4px; }
.customer-heading strong, .customer-heading small { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.customer-heading strong { font-size: 14px; }
.customer-heading small { color: #6d7873; font-size: 10px; }
.conversation-actions { flex: 0 0 auto; display: flex; align-items: center; gap: 8px; }
.current-status { padding: 5px 8px; border-radius: 4px; font-size: 9px; }
.conversation-actions button { min-height: 36px; display: flex; align-items: center; gap: 7px; border-radius: 5px; padding: 0 11px; cursor: pointer; font-size: 11px; }
.claim-button { border: 1px solid #116149; background: #116149; color: white; }
.release-button { border: 1px solid #c9d3ce; background: white; color: #3d4b45; }
.conversation-actions button:disabled { opacity: .6; cursor: wait; }
.agent-message-list { min-height: 0; height: 100%; overflow-y: auto; overflow-x: hidden; overscroll-behavior: contain; scrollbar-gutter: stable; }
.agent-message { width: min(760px, calc(100% - 40px)); margin: 0 auto; padding: 22px 0; display: grid; grid-template-columns: 32px minmax(0, 1fr); gap: 11px; border-bottom: 1px solid #e6eae7; }
.message-icon { width: 31px; height: 31px; display: grid; place-items: center; border-radius: 5px; background: #e4efe9; color: #116149; }
.agent-message.user .message-icon { background: #f5e9bc; color: #655217; }
.agent-message header { min-height: 25px; display: flex; align-items: baseline; gap: 8px; }
.agent-message header strong { font-size: 12px; }
.agent-message header em { padding: 2px 5px; border-radius: 3px; background: #dceee7; color: #125a44; font-size: 8px; font-style: normal; }
.agent-message header time { color: #87908c; font-size: 9px; }
.agent-message p { margin: 0; color: #27312d; font-size: 13px; line-height: 1.8; white-space: pre-wrap; overflow-wrap: anywhere; }
.agent-message figure { width: min(340px, 100%); margin: 10px 0 0; overflow: hidden; border: 1px solid #d9dfdb; border-radius: 5px; background: #f2f5f3; }
.agent-message figure img { display: block; width: 100%; max-height: 260px; object-fit: contain; }
.agent-message figcaption { padding: 6px 8px; color: #6d7873; font-size: 9px; }
.agent-composer-area { padding: 10px 20px 12px; border-top: 1px solid #d9dfdb; background: white; }
.claim-hint { width: min(760px, 100%); margin: 0 auto 7px; display: flex; align-items: center; gap: 7px; color: #6d7873; font-size: 10px; }
.agent-error { width: min(760px, 100%); margin: 0 auto 7px; color: #a34435; font-size: 11px; }
.agent-composer { width: min(760px, 100%); min-height: 62px; margin: 0 auto; display: grid; grid-template-columns: minmax(0, 1fr) 40px; gap: 8px; align-items: end; padding: 8px; border: 1px solid #bac6c0; border-radius: 6px; background: white; }
.agent-composer:focus-within { border-color: #116149; box-shadow: 0 0 0 3px #e4efea; }
.agent-composer.disabled { background: #f2f4f3; border-color: #d7dcda; }
.agent-composer textarea { width: 100%; min-height: 42px; max-height: 120px; resize: none; border: 0; outline: 0; padding: 8px; background: transparent; color: #17201d; line-height: 1.45; }
.agent-composer button { width: 38px; height: 38px; display: grid; place-items: center; border: 0; border-radius: 5px; background: #116149; color: white; cursor: pointer; }
.agent-composer button:disabled { background: #b9c4bf; cursor: not-allowed; }
.empty-conversation { height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center; color: #6f7b76; }
.empty-conversation h2 { margin: 14px 0 6px; color: #26312c; font-size: 18px; }
.empty-conversation p { margin: 0; font-size: 11px; }
.spin { animation: spin .9s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (max-width: 980px) {
  .admin-conversation-workspace { grid-template-columns: minmax(260px, 310px) minmax(0, 1fr); }
  .current-status { display: none; }
}
@media (max-width: 760px) {
  .admin-conversation-workspace { grid-column: 1; grid-template-columns: 1fr; }
  .inbox-panel { display: none; }
  .agent-chat-header { padding: 0 12px 0 55px; }
  .customer-heading .customer-avatar { display: none; }
  .conversation-actions button { width: 36px; padding: 0; justify-content: center; }
  .conversation-actions button { font-size: 0; }
  .agent-message { width: calc(100% - 28px); }
  .agent-composer-area { padding: 9px 10px 10px; }
}
</style>
