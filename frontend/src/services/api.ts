const API_ROOT = '/api/v1'

export interface User {
  id: string
  username: string
  display_name: string
  role: string
}

export interface Conversation {
  id: string
  title: string
  status: string
  active_intent: string | null
  created_at: string
  updated_at: string
}

export interface Citation {
  title: string
  section?: string
  excerpt: string
  score: number
}

export interface ToolTrace {
  name: string
  status: string
  summary: string
}

export interface MessageAttachment {
  name: string
  data_url: string
}

export interface Message {
  id: string
  role: 'user' | 'assistant'
  content: string
  metadata_json: {
    intent?: string
    citations?: Citation[]
    tools?: ToolTrace[]
    suggestions?: string[]
    attachment?: MessageAttachment
    sender_type?: 'human'
    sender_name?: string
  }
  created_at: string
}

export interface AdminConversation {
  id: string
  title: string
  status: string
  active_intent: string | null
  user_id: string
  user_display_name: string
  user_username: string
  last_message: string
  last_message_role: string | null
  last_message_at: string | null
  handoff_status: string | null
  created_at: string
  updated_at: string
}

export interface Order {
  order_no: string
  product_name: string
  quantity: number
  amount_cents: number
  status: string
  created_at: string
}

export interface Refund {
  id: string
  refund_no: string
  order_no: string
  product_name: string
  user_id: string
  user_display_name: string
  user_username: string
  reason: string
  amount_cents: number
  status: 'SUBMITTED' | 'APPROVED' | 'REJECTED'
  created_at: string
}

export interface DemoAccount {
  username: string
  password: string
  label: string
}

export interface Dashboard {
  products: number
  orders: number
  conversations: number
  refunds: number
  tickets: number
  handoffs: number
}

export interface KnowledgeDocument {
  name: string
  title: string
  size: number
  status: string
}

export interface AuditEvent {
  id: string
  event_type: string
  payload: Record<string, unknown>
  user_id?: string
  conversation_id?: string
  created_at: string
}

let token = localStorage.getItem('customer_service_token') || ''

export function setToken(value: string) {
  token = value
  localStorage.setItem('customer_service_token', value)
}

export function clearToken() {
  token = ''
  localStorage.removeItem('customer_service_token')
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  if (!(options.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch(`${API_ROOT}${path}`, { ...options, headers })
  if (!response.ok) {
    let message = `请求失败（${response.status}）`
    try {
      const body = await response.json()
      message = body.detail || body.error?.message || message
    } catch {
      // Keep the fallback error.
    }
    throw new Error(message)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export const api = {
  demoAccounts: () => request<DemoAccount[]>('/demo/accounts'),
  login: (username: string, password: string) =>
    request<{ access_token: string; user: User }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),
  me: () => request<User>('/auth/me'),
  conversations: () => request<Conversation[]>('/conversations'),
  createConversation: () =>
    request<Conversation>('/conversations', { method: 'POST', body: JSON.stringify({ title: '新会话' }) }),
  messages: (conversationId: string) => request<Message[]>(`/conversations/${conversationId}/messages`),
  sendMessage: (conversationId: string, content: string, attachment?: MessageAttachment | null) =>
    request<{ message: Message | null; intent: string; suggestions: string[] }>(`/conversations/${conversationId}/messages`, {
      method: 'POST',
      body: JSON.stringify({
        content,
        image_data: attachment?.data_url || null,
        image_name: attachment?.name || null,
      }),
    }),
  orders: () => request<Order[]>('/orders'),
  refunds: () => request<Refund[]>('/refunds'),
  adminConversations: () => request<AdminConversation[]>('/admin/conversations'),
  adminMessages: (conversationId: string) => request<Message[]>(`/admin/conversations/${conversationId}/messages`),
  claimConversation: (conversationId: string) =>
    request<AdminConversation>(`/admin/conversations/${conversationId}/claim`, { method: 'POST' }),
  releaseConversation: (conversationId: string) =>
    request<AdminConversation>(`/admin/conversations/${conversationId}/release`, { method: 'POST' }),
  adminSendMessage: (conversationId: string, content: string) =>
    request<Message>(`/admin/conversations/${conversationId}/messages`, {
      method: 'POST',
      body: JSON.stringify({ content }),
    }),
  adminRefunds: () => request<Refund[]>('/admin/refunds'),
  reviewRefund: (refundId: string, action: 'APPROVE' | 'REJECT', note: string) =>
    request<Refund>(`/admin/refunds/${refundId}/review`, {
      method: 'POST',
      body: JSON.stringify({ action, note }),
    }),
  dashboard: () => request<Dashboard>('/admin/dashboard'),
  knowledge: () => request<KnowledgeDocument[]>('/admin/knowledge'),
  audit: () => request<AuditEvent[]>('/admin/audit'),
  knowledgeSearch: (query: string) => request<Citation[]>(`/admin/knowledge/search?q=${encodeURIComponent(query)}`),
  uploadKnowledge: (file: File) => {
    const body = new FormData()
    body.append('file', file)
    return request<KnowledgeDocument>('/admin/knowledge', { method: 'POST', body })
  },
  deleteKnowledge: (name: string) => request<void>(`/admin/knowledge/${encodeURIComponent(name)}`, { method: 'DELETE' }),
}
