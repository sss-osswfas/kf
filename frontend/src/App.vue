<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  ArrowRight,
  BookOpenText,
  Bot,
  Camera,
  CheckCircle2,
  ChevronLeft,
  CircleUserRound,
  ClipboardList,
  Database,
  Headphones,
  Image as ImageIcon,
  LoaderCircle,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquarePlus,
  MessagesSquare,
  PackageCheck,
  PanelRightClose,
  PanelRightOpen,
  Plus,
  ReceiptText,
  SearchCheck,
  Send,
  ShieldCheck,
  Sparkles,
  UserRoundCog,
  Wrench,
  X,
} from 'lucide-vue-next'
import { api, clearToken, setToken, type Conversation, type DemoAccount, type Message, type MessageAttachment, type Order, type Refund, type User } from './services/api'
import AdminDashboard from './components/AdminDashboard.vue'
import AdminConversations from './components/AdminConversations.vue'
import AdminRefunds from './components/AdminRefunds.vue'

const user = ref<User | null>(null)
const accounts = ref<DemoAccount[]>([])
const conversations = ref<Conversation[]>([])
const activeConversation = ref<Conversation | null>(null)
const messages = ref<Message[]>([])
const orders = ref<Order[]>([])
const refunds = ref<Refund[]>([])
const input = ref('')
const loading = ref(false)
const loginLoading = ref('')
const error = ref('')
const sidebarOpen = ref(false)
const contextOpen = ref(true)
const messageList = ref<HTMLElement | null>(null)
const photoInput = ref<HTMLInputElement | null>(null)
const cameraInput = ref<HTMLInputElement | null>(null)
const selectedImage = ref<MessageAttachment | null>(null)
const attachmentMenuOpen = ref(false)
const adminView = ref<'dashboard' | 'conversations' | 'refunds'>('dashboard')
let messagePoller: number | undefined

const starterPrompts = [
  { icon: PackageCheck, label: '查耳机物流', prompt: '我的耳机到哪里了？' },
  { icon: BookOpenText, label: '咨询退货规则', prompt: '七天退货需要满足什么条件？' },
  { icon: ClipboardList, label: '查看全部订单', prompt: '查看我的订单' },
  { icon: Headphones, label: '耳机故障排查', prompt: '耳机只有一边有声音怎么办？' },
]

const latestSuggestions = computed(() => {
  const latest = [...messages.value].reverse().find((message) => message.role === 'assistant')
  return latest?.metadata_json?.suggestions || []
})

const statusMap: Record<string, string> = {
  PENDING_PAYMENT: '待付款',
  PAID: '已付款',
  SHIPPED: '已发货',
  IN_TRANSIT: '运输中',
  DELIVERED: '已签收',
  CANCELLED: '已取消',
  REFUNDED: '已退款',
}

const refundStatusMap: Record<string, string> = {
  SUBMITTED: '待管理员审核',
  APPROVED: '已批准',
  REJECTED: '已驳回',
}

onMounted(async () => {
  try {
    accounts.value = await api.demoAccounts()
    const saved = localStorage.getItem('customer_service_token')
    if (saved) {
      user.value = await api.me()
      await loadWorkspace()
    }
  } catch {
    clearToken()
    user.value = null
  }
  messagePoller = window.setInterval(refreshCustomerMessages, 5000)
})

onBeforeUnmount(() => window.clearInterval(messagePoller))

async function login(account: DemoAccount) {
  loginLoading.value = account.username
  error.value = ''
  try {
    const result = await api.login(account.username, account.password)
    setToken(result.access_token)
    user.value = result.user
    await loadWorkspace()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '登录失败'
  } finally {
    loginLoading.value = ''
  }
}

async function loadWorkspace() {
  if (user.value?.role === 'ADMIN') {
    conversations.value = []
    activeConversation.value = null
    messages.value = []
    orders.value = []
    refunds.value = []
    return
  }
  const [conversationRows, orderRows, refundRows] = await Promise.all([api.conversations(), api.orders(), api.refunds()])
  conversations.value = conversationRows
  orders.value = orderRows
  refunds.value = refundRows
  if (conversationRows.length) {
    await selectConversation(conversationRows[0])
  } else {
    await newConversation()
  }
}

async function newConversation() {
  const conversation = await api.createConversation()
  conversations.value.unshift(conversation)
  activeConversation.value = conversation
  messages.value = []
  sidebarOpen.value = false
}

async function selectConversation(conversation: Conversation) {
  activeConversation.value = conversation
  messages.value = await api.messages(conversation.id)
  sidebarOpen.value = false
  await scrollBottom()
}

async function send(content?: string) {
  const text = (content ?? input.value).trim()
  const attachment = content === undefined ? selectedImage.value : null
  if ((!text && !attachment) || loading.value || !activeConversation.value) return
  input.value = ''
  selectedImage.value = null
  attachmentMenuOpen.value = false
  error.value = ''
  const optimistic: Message = {
    id: `pending-${Date.now()}`,
    role: 'user',
    content: text,
    metadata_json: attachment ? { attachment } : {},
    created_at: new Date().toISOString(),
  }
  messages.value.push(optimistic)
  loading.value = true
  await scrollBottom()
  try {
    await api.sendMessage(activeConversation.value.id, text, attachment)
    messages.value = await api.messages(activeConversation.value.id)
    const refreshed = await api.conversations()
    conversations.value = refreshed
    activeConversation.value = refreshed.find((item) => item.id === activeConversation.value?.id) || activeConversation.value
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '消息发送失败'
    messages.value = messages.value.filter((message) => message.id !== optimistic.id)
    input.value = text
    selectedImage.value = attachment
  } finally {
    loading.value = false
    await scrollBottom()
  }
}

async function refreshCustomerMessages() {
  if (user.value?.role === 'ADMIN' || !activeConversation.value || loading.value) return
  try {
    const [rows, orderRows, refundRows] = await Promise.all([
      api.messages(activeConversation.value.id),
      api.orders(),
      api.refunds(),
    ])
    orders.value = orderRows
    refunds.value = refundRows
    const latestId = messages.value[messages.value.length - 1]?.id
    const nextLatestId = rows[rows.length - 1]?.id
    if (rows.length !== messages.value.length || latestId !== nextLatestId) {
      messages.value = rows
      await scrollBottom()
    }
  } catch {
    // 保留当前消息，短暂的轮询失败不打断用户输入。
  }
}

function switchAdminView(view: 'dashboard' | 'conversations' | 'refunds') {
  adminView.value = view
  sidebarOpen.value = false
}

function openPhotoPicker() {
  attachmentMenuOpen.value = false
  photoInput.value?.click()
}

function openCamera() {
  attachmentMenuOpen.value = false
  cameraInput.value?.click()
}

function handleImageSelection(event: Event) {
  const target = event.target as HTMLInputElement
  const file = target.files?.[0]
  target.value = ''
  if (!file) return
  if (!file.type.startsWith('image/')) {
    error.value = '请选择图片格式的文件'
    return
  }
  if (file.size > 5 * 1024 * 1024) {
    error.value = '图片不能超过 5 MB'
    return
  }
  const reader = new FileReader()
  reader.onload = () => {
    selectedImage.value = { name: file.name || `photo-${Date.now()}.jpg`, data_url: String(reader.result) }
    error.value = ''
  }
  reader.onerror = () => {
    error.value = '图片读取失败，请重新选择'
  }
  reader.readAsDataURL(file)
}

function handleKeydown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    send()
  }
}

function logout() {
  clearToken()
  user.value = null
  conversations.value = []
  messages.value = []
  activeConversation.value = null
}

async function scrollBottom() {
  await nextTick()
  if (messageList.value) messageList.value.scrollTop = messageList.value.scrollHeight
}

function formatTime(value: string) {
  return new Intl.DateTimeFormat('zh-CN', { hour: '2-digit', minute: '2-digit' }).format(new Date(value))
}

function formatMoney(cents: number) {
  return `¥${(cents / 100).toFixed(2)}`
}
</script>

<template>
  <main v-if="!user" class="login-page">
    <section class="login-shell">
      <div class="login-intro">
        <div class="brand-mark"><Bot :size="28" /></div>
        <p class="eyebrow">AI APPLICATION LAB</p>
        <h1>智能客服验证平台</h1>
        <p class="login-copy">在可控的模拟业务中，验证 RAG、Agent 工具调用、多轮状态与业务安全。</p>
        <div class="capability-list">
          <span><SearchCheck :size="18" /> 有引用的知识回答</span>
          <span><Wrench :size="18" /> 可审计的工具调用</span>
          <span><ShieldCheck :size="18" /> 权限与操作确认</span>
        </div>
      </div>
      <div class="login-panel">
        <div>
          <p class="eyebrow">DEMO ACCESS</p>
          <h2>选择演示身份</h2>
          <p>不同账号拥有隔离的订单数据，便于验证对象级权限。</p>
        </div>
        <div class="account-list">
          <button v-for="account in accounts" :key="account.username" class="account-row" :disabled="!!loginLoading" @click="login(account)">
            <span class="account-icon"><UserRoundCog v-if="account.username.startsWith('admin')" :size="20" /><CircleUserRound v-else :size="20" /></span>
            <span><strong>{{ account.label }}</strong><small>{{ account.username }}</small></span>
            <LoaderCircle v-if="loginLoading === account.username" class="spin" :size="18" />
            <ArrowRight v-else :size="18" />
          </button>
        </div>
        <p v-if="error" class="error-line">{{ error }}</p>
        <p class="login-note">演示数据不会产生真实订单、退款或资金操作。</p>
      </div>
    </section>
  </main>

  <main v-else class="app-shell">
    <button class="mobile-menu icon-button" title="打开会话列表" @click="sidebarOpen = true"><Menu :size="20" /></button>
    <aside class="sidebar" :class="{ open: sidebarOpen }">
      <div class="sidebar-brand">
        <span class="brand-mark small"><Bot :size="20" /></span>
        <div><strong>智能客服</strong><small>验证工作台</small></div>
        <button class="close-mobile icon-button" title="关闭会话列表" @click="sidebarOpen = false"><X :size="19" /></button>
      </div>
      <template v-if="user.role === 'ADMIN'">
        <p class="section-label admin-section-label">管理功能</p>
        <nav class="admin-navigation">
          <button :class="{ active: adminView === 'dashboard' }" @click="switchAdminView('dashboard')"><LayoutDashboard :size="18" /><span>运营概览</span></button>
          <button :class="{ active: adminView === 'conversations' }" @click="switchAdminView('conversations')"><MessagesSquare :size="18" /><span>用户会话</span></button>
          <button :class="{ active: adminView === 'refunds' }" @click="switchAdminView('refunds')"><ReceiptText :size="18" /><span>退款审核</span></button>
        </nav>
      </template>
      <template v-else>
        <button class="new-chat" @click="newConversation"><MessageSquarePlus :size="18" /> 新建会话</button>
        <p class="section-label">最近会话</p>
        <nav class="conversation-list">
        <button v-for="conversation in conversations" :key="conversation.id" :class="{ active: activeConversation?.id === conversation.id }" @click="selectConversation(conversation)">
          <span>{{ conversation.title }}</span>
          <small>{{ conversation.active_intent || '普通对话' }}</small>
        </button>
        </nav>
      </template>
      <div class="user-block">
        <span class="user-avatar">{{ user.display_name.slice(0, 1) }}</span>
        <span><strong>{{ user.display_name }}</strong><small>{{ user.role }}</small></span>
        <button class="icon-button" title="退出登录" @click="logout"><LogOut :size="18" /></button>
      </div>
    </aside>
    <div v-if="sidebarOpen" class="mobile-backdrop" @click="sidebarOpen = false" />

    <AdminDashboard v-if="user.role === 'ADMIN' && adminView === 'dashboard'" />
    <AdminConversations v-else-if="user.role === 'ADMIN' && adminView === 'conversations'" />
    <AdminRefunds v-else-if="user.role === 'ADMIN' && adminView === 'refunds'" />

    <section v-else class="chat-workspace">
      <header class="workspace-header">
        <div>
          <p class="eyebrow">LANGGRAPH WORKFLOW</p>
          <h2>{{ activeConversation?.title || '新会话' }}</h2>
        </div>
        <div class="header-status"><span /> Mock 模型 · LlamaIndex RAG</div>
        <button class="icon-button" :title="contextOpen ? '关闭业务面板' : '打开业务面板'" @click="contextOpen = !contextOpen">
          <PanelRightClose v-if="contextOpen" :size="20" /><PanelRightOpen v-else :size="20" />
        </button>
      </header>

      <div ref="messageList" class="message-list">
        <section v-if="!messages.length" class="empty-state">
          <span class="empty-icon"><Sparkles :size="26" /></span>
          <h2>从一个可验证的问题开始</h2>
          <p>系统会展示知识引用和工具轨迹，业务操作在确认前不会执行。</p>
          <div class="starter-grid">
            <button v-for="item in starterPrompts" :key="item.label" @click="send(item.prompt)">
              <component :is="item.icon" :size="19" />
              <span><strong>{{ item.label }}</strong><small>{{ item.prompt }}</small></span>
              <ArrowRight :size="17" />
            </button>
          </div>
        </section>

        <article v-for="message in messages" :key="message.id" class="message-row" :class="message.role">
          <div class="message-avatar"><Bot v-if="message.role === 'assistant'" :size="19" /><CircleUserRound v-else :size="19" /></div>
          <div class="message-body">
            <div class="message-meta"><strong>{{ message.role === 'assistant' ? (message.metadata_json?.sender_name || '智能客服') : user.display_name }}</strong><time>{{ formatTime(message.created_at) }}</time></div>
            <div v-if="message.content" class="message-content">{{ message.content }}</div>
            <figure v-if="message.metadata_json?.attachment" class="message-attachment">
              <img :src="message.metadata_json.attachment.data_url" :alt="message.metadata_json.attachment.name" />
              <figcaption>{{ message.metadata_json.attachment.name }}</figcaption>
            </figure>
            <div v-if="message.metadata_json?.tools?.length" class="trace-list">
              <span v-for="tool in message.metadata_json.tools" :key="tool.name"><Wrench :size="14" /> {{ tool.name }} · {{ tool.summary }}</span>
            </div>
            <details v-if="message.metadata_json?.citations?.length" class="citations">
              <summary><BookOpenText :size="15" /> 查看 {{ message.metadata_json.citations.length }} 条引用来源</summary>
              <div v-for="(citation, index) in message.metadata_json.citations" :key="`${citation.title}-${index}`" class="citation-item">
                <strong>[{{ index + 1 }}] {{ citation.title }}<span v-if="citation.section"> · {{ citation.section }}</span></strong>
                <p>{{ citation.excerpt }}</p>
                <small>相关度 {{ citation.score.toFixed(3) }}</small>
              </div>
            </details>
          </div>
        </article>

        <article v-if="loading" class="message-row assistant">
          <div class="message-avatar"><Bot :size="19" /></div>
          <div class="message-body thinking"><LoaderCircle class="spin" :size="17" /> 正在经过工作流处理并校验业务数据…</div>
        </article>
      </div>

      <footer class="composer-area">
        <div v-if="latestSuggestions.length" class="suggestion-row">
          <button v-for="suggestion in latestSuggestions" :key="suggestion" @click="send(suggestion)">{{ suggestion }}</button>
        </div>
        <p v-if="error" class="error-line composer-error">{{ error }}</p>
        <div v-if="attachmentMenuOpen" class="attachment-menu">
          <button type="button" @click="openPhotoPicker"><ImageIcon :size="18" /><span>照片</span></button>
          <button type="button" @click="openCamera"><Camera :size="18" /><span>拍照</span></button>
        </div>
        <input ref="photoInput" class="visually-hidden" type="file" accept="image/jpeg,image/png,image/webp,image/gif" @change="handleImageSelection" />
        <input ref="cameraInput" class="visually-hidden" type="file" accept="image/*" capture="environment" @change="handleImageSelection" />
        <div class="composer">
          <button class="attach-button" type="button" title="添加图片" :aria-expanded="attachmentMenuOpen" @click="attachmentMenuOpen = !attachmentMenuOpen"><Plus :size="20" /></button>
          <div class="composer-input">
            <div v-if="selectedImage" class="selected-image">
              <img :src="selectedImage.data_url" alt="待发送图片" />
              <span>{{ selectedImage.name }}</span>
              <button type="button" title="移除图片" @click="selectedImage = null"><X :size="15" /></button>
            </div>
            <textarea v-model="input" rows="1" maxlength="4000" placeholder="咨询商品、订单、物流或售后问题…" @keydown="handleKeydown" />
          </div>
          <button class="send-button" :disabled="(!input.trim() && !selectedImage) || loading" title="发送消息" @click="send()"><Send :size="19" /></button>
        </div>
        <p class="composer-note">AI 回答可能存在误差；模拟退款需要明确确认，且不会产生真实资金操作。</p>
      </footer>
    </section>

    <aside v-if="user.role !== 'ADMIN' && contextOpen" class="context-panel">
      <div class="context-header">
        <div><p class="eyebrow">BUSINESS SANDBOX</p><h3>当前账号数据</h3></div>
        <button class="icon-button context-close" title="关闭业务面板" @click="contextOpen = false"><ChevronLeft :size="19" /></button>
      </div>
      <div class="context-scroll">
        <section class="context-section">
          <div class="section-title"><span><Database :size="17" /> 模拟订单</span><small>{{ orders.length }} 条</small></div>
          <div class="order-list">
            <button v-for="order in orders" :key="order.order_no" @click="send(`查看 ${order.order_no}`)">
              <div><strong>{{ order.product_name }}</strong><small>{{ order.order_no }}</small></div>
              <div class="order-tail"><span :class="`status-${order.status.toLowerCase()}`">{{ statusMap[order.status] || order.status }}</span><strong>{{ formatMoney(order.amount_cents) }}</strong></div>
            </button>
          </div>
        </section>
        <section class="context-section">
          <div class="section-title"><span><ReceiptText :size="17" /> 退款申请</span><small>{{ refunds.length }} 条</small></div>
          <div class="refund-list">
            <article v-for="refund in refunds" :key="refund.id">
              <div><strong>{{ refund.product_name }}</strong><small>{{ refund.refund_no }} · {{ refund.order_no }}</small></div>
              <div class="refund-tail"><span :class="`refund-${refund.status.toLowerCase()}`">{{ refundStatusMap[refund.status] || refund.status }}</span><strong>{{ formatMoney(refund.amount_cents) }}</strong></div>
            </article>
            <p v-if="!refunds.length" class="empty-refunds">暂无退款申请</p>
          </div>
        </section>
        <section class="context-section validation-section">
          <div class="section-title"><span><ShieldCheck :size="17" /> 验证重点</span></div>
          <ul>
            <li><CheckCircle2 :size="16" /> 知识回答必须显示引用</li>
            <li><CheckCircle2 :size="16" /> 订单数据按用户隔离</li>
            <li><CheckCircle2 :size="16" /> 退款操作需要二次确认</li>
            <li><CheckCircle2 :size="16" /> 工具调用留下审计轨迹</li>
          </ul>
        </section>
      </div>
    </aside>
  </main>
</template>
