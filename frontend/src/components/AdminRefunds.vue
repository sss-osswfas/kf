<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  Check,
  CircleDollarSign,
  Clock3,
  LoaderCircle,
  ReceiptText,
  RefreshCw,
  ShieldCheck,
  UserRound,
  X,
} from 'lucide-vue-next'
import { api, type Refund } from '../services/api'

type RefundFilter = 'SUBMITTED' | 'ALL' | 'DONE'

const refunds = ref<Refund[]>([])
const activeRefund = ref<Refund | null>(null)
const filter = ref<RefundFilter>('SUBMITTED')
const note = ref('')
const loading = ref(true)
const busy = ref(false)
const error = ref('')

const filteredRefunds = computed(() => refunds.value.filter((refund) => {
  if (filter.value === 'SUBMITTED') return refund.status === 'SUBMITTED'
  if (filter.value === 'DONE') return refund.status !== 'SUBMITTED'
  return true
}))

const pendingCount = computed(() => refunds.value.filter((refund) => refund.status === 'SUBMITTED').length)

onMounted(load)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const rows = await api.adminRefunds()
    refunds.value = rows
    if (activeRefund.value) activeRefund.value = rows.find((item) => item.id === activeRefund.value?.id) || null
    if (!activeRefund.value && rows.length) {
      activeRefund.value = rows.find((item) => item.status === 'SUBMITTED') || rows[0]
    }
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '退款申请加载失败'
  } finally {
    loading.value = false
  }
}

function selectRefund(refund: Refund) {
  activeRefund.value = refund
  note.value = ''
  error.value = ''
}

async function review(action: 'APPROVE' | 'REJECT') {
  if (!activeRefund.value || activeRefund.value.status !== 'SUBMITTED' || busy.value) return
  const actionText = action === 'APPROVE' ? '批准' : '驳回'
  if (!window.confirm(`确认${actionText}退款申请 ${activeRefund.value.refund_no} 吗？`)) return
  busy.value = true
  error.value = ''
  try {
    const updated = await api.reviewRefund(activeRefund.value.id, action, note.value.trim())
    const index = refunds.value.findIndex((item) => item.id === updated.id)
    if (index >= 0) refunds.value[index] = updated
    activeRefund.value = updated
    note.value = ''
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '退款审核失败'
  } finally {
    busy.value = false
  }
}

function statusLabel(status: Refund['status']) {
  return { SUBMITTED: '待审核', APPROVED: '已批准', REJECTED: '已驳回' }[status]
}

function formatMoney(cents: number) {
  return `¥${(cents / 100).toFixed(2)}`
}

function formatTime(value: string) {
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(value))
}
</script>

<template>
  <section class="refund-workspace">
    <header class="refund-header">
      <div><p>REFUND REVIEW</p><h1>退款审核</h1><span>审核用户已确认提交的模拟退款申请。</span></div>
      <div class="header-summary"><Clock3 :size="17" /><span><strong>{{ pendingCount }}</strong><small>待审核</small></span></div>
      <button title="刷新退款申请" :disabled="loading" @click="load"><RefreshCw :class="{ spin: loading }" :size="17" /> 刷新</button>
    </header>

    <div v-if="error" class="refund-error"><ShieldCheck :size="16" /> {{ error }}</div>

    <div class="refund-content">
      <aside class="refund-queue">
        <nav class="refund-filters">
          <button :class="{ active: filter === 'SUBMITTED' }" @click="filter = 'SUBMITTED'">待审核</button>
          <button :class="{ active: filter === 'ALL' }" @click="filter = 'ALL'">全部</button>
          <button :class="{ active: filter === 'DONE' }" @click="filter = 'DONE'">已处理</button>
        </nav>
        <div class="refund-items">
          <div v-if="loading" class="refund-state"><LoaderCircle class="spin" :size="21" /> 正在加载申请…</div>
          <button
            v-for="refund in filteredRefunds"
            :key="refund.id"
            class="refund-item"
            :class="{ active: activeRefund?.id === refund.id }"
            @click="selectRefund(refund)"
          >
            <span class="refund-item-line"><strong>{{ refund.product_name }}</strong><time>{{ formatTime(refund.created_at) }}</time></span>
            <span>{{ refund.refund_no }}</span>
            <small>{{ refund.user_display_name }} · {{ refund.order_no }}</small>
            <em :class="refund.status.toLowerCase()">{{ statusLabel(refund.status) }}</em>
          </button>
          <div v-if="!loading && !filteredRefunds.length" class="refund-state"><ReceiptText :size="22" /> 当前分类没有退款申请</div>
        </div>
      </aside>

      <section v-if="activeRefund" class="refund-detail">
        <header class="detail-header">
          <div><p>退款单号</p><h2>{{ activeRefund.refund_no }}</h2></div>
          <span :class="activeRefund.status.toLowerCase()">{{ statusLabel(activeRefund.status) }}</span>
        </header>

        <div class="detail-scroll">
          <section class="detail-band amount-band">
            <CircleDollarSign :size="22" />
            <div><small>退款金额</small><strong>{{ formatMoney(activeRefund.amount_cents) }}</strong></div>
          </section>
          <section class="detail-band">
            <div class="detail-title"><ReceiptText :size="17" /> 订单信息</div>
            <dl>
              <div><dt>订单号</dt><dd>{{ activeRefund.order_no }}</dd></div>
              <div><dt>商品</dt><dd>{{ activeRefund.product_name }}</dd></div>
              <div><dt>提交时间</dt><dd>{{ formatTime(activeRefund.created_at) }}</dd></div>
            </dl>
          </section>
          <section class="detail-band">
            <div class="detail-title"><UserRound :size="17" /> 申请用户</div>
            <dl>
              <div><dt>姓名</dt><dd>{{ activeRefund.user_display_name }}</dd></div>
              <div><dt>账号</dt><dd>{{ activeRefund.user_username }}</dd></div>
            </dl>
          </section>
          <section class="detail-band reason-band">
            <div class="detail-title"><ShieldCheck :size="17" /> 退款原因</div>
            <p>{{ activeRefund.reason }}</p>
          </section>
        </div>

        <footer class="review-actions">
          <template v-if="activeRefund.status === 'SUBMITTED'">
            <label for="review-note">审核备注（选填）</label>
            <textarea id="review-note" v-model="note" rows="2" maxlength="500" placeholder="备注会随审核结果通知用户" />
            <div>
              <button class="reject-button" :disabled="busy" @click="review('REJECT')"><X :size="17" /> 驳回申请</button>
              <button class="approve-button" :disabled="busy" @click="review('APPROVE')">
                <LoaderCircle v-if="busy" class="spin" :size="17" /><Check v-else :size="17" /> 批准退款
              </button>
            </div>
          </template>
          <div v-else class="review-complete"><Check v-if="activeRefund.status === 'APPROVED'" :size="18" /><X v-else :size="18" /> 该申请已完成审核，不能重复操作。</div>
        </footer>
      </section>

      <section v-else class="refund-empty"><ReceiptText :size="30" /><h2>选择一条退款申请</h2><p>查看申请详情后执行审核。</p></section>
    </div>
  </section>
</template>

<style scoped>
.refund-workspace { grid-column: 2 / -1; min-width: 0; min-height: 0; height: 100%; overflow: hidden; display: grid; grid-template-rows: 104px auto minmax(0, 1fr); background: #f4f6f4; }
.refund-header { min-width: 0; display: flex; align-items: center; gap: 24px; padding: 0 28px; border-bottom: 1px solid #d9dfdb; background: white; }
.refund-header > div:first-child { min-width: 0; flex: 1; }
.refund-header p { margin: 0 0 4px; color: #116149; font-size: 9px; font-weight: 800; }
.refund-header h1 { margin: 0 0 5px; font-size: 21px; }
.refund-header > div:first-child > span { color: #6b7772; font-size: 11px; }
.refund-header > button { min-height: 36px; display: flex; align-items: center; gap: 7px; padding: 0 11px; border: 1px solid #cbd4cf; border-radius: 5px; background: white; cursor: pointer; }
.header-summary { flex: 0 0 auto; display: flex; align-items: center; gap: 9px; color: #80630d; }
.header-summary > span { display: grid; gap: 2px; }
.header-summary strong { font-size: 17px; }
.header-summary small { color: #6b7772; font-size: 9px; }
.refund-error { min-height: 42px; display: flex; align-items: center; gap: 8px; padding: 0 28px; border-bottom: 1px solid #e1c9c4; background: #fff5f3; color: #974639; font-size: 11px; }
.refund-content { min-width: 0; min-height: 0; overflow: hidden; display: grid; grid-template-columns: minmax(300px, 380px) minmax(0, 1fr); }
.refund-queue { min-width: 0; min-height: 0; overflow: hidden; display: grid; grid-template-rows: 55px minmax(0, 1fr); border-right: 1px solid #d9dfdb; background: white; }
.refund-filters { padding: 10px 12px; display: grid; grid-template-columns: repeat(3, 1fr); gap: 5px; border-bottom: 1px solid #e2e6e3; }
.refund-filters button { border: 1px solid transparent; border-radius: 4px; background: #f0f3f1; color: #58645f; font-size: 10px; cursor: pointer; }
.refund-filters button.active { border-color: #9cb9ae; background: #e4efea; color: #0d5942; font-weight: 700; }
.refund-items { min-height: 0; overflow-y: auto; overscroll-behavior: contain; scrollbar-gutter: stable; }
.refund-item { position: relative; width: 100%; min-height: 108px; display: grid; align-content: start; gap: 5px; padding: 15px 15px; border: 0; border-bottom: 1px solid #e6eae7; background: white; text-align: left; cursor: pointer; }
.refund-item:hover { background: #f7f9f8; }
.refund-item.active { background: #edf4f1; box-shadow: inset 3px 0 #116149; }
.refund-item-line { min-width: 0; display: flex; justify-content: space-between; gap: 8px; }
.refund-item-line strong { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; font-size: 12px; }
.refund-item-line time { flex: 0 0 auto; color: #87908c; font-size: 8px; }
.refund-item > span:nth-child(2) { color: #46534e; font-size: 10px; }
.refund-item small { color: #77817d; font-size: 9px; }
.refund-item em, .detail-header > span { width: max-content; margin-top: 3px; padding: 3px 7px; border-radius: 3px; font-size: 8px; font-style: normal; }
.submitted { color: #775a0a; background: #f7edc8; }
.approved { color: #125a44; background: #dceee7; }
.rejected { color: #8b4438; background: #f5e3df; }
.refund-state { min-height: 120px; display: flex; align-items: center; justify-content: center; gap: 8px; color: #74807b; font-size: 11px; }
.refund-detail { min-width: 0; min-height: 0; overflow: hidden; display: grid; grid-template-rows: 70px minmax(0, 1fr) auto; background: #fafbfa; }
.detail-header { min-width: 0; display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 0 24px; border-bottom: 1px solid #d9dfdb; background: white; }
.detail-header p { margin: 0 0 4px; color: #6d7873; font-size: 9px; }
.detail-header h2 { margin: 0; font-size: 15px; }
.detail-scroll { min-height: 0; overflow-y: auto; overscroll-behavior: contain; scrollbar-gutter: stable; }
.detail-band { padding: 20px 26px; border-bottom: 1px solid #e0e5e2; }
.amount-band { min-height: 86px; display: flex; align-items: center; gap: 12px; color: #116149; background: white; }
.amount-band div { display: grid; gap: 3px; }
.amount-band small { color: #6d7873; font-size: 9px; }
.amount-band strong { color: #17201d; font-size: 22px; }
.detail-title { display: flex; align-items: center; gap: 8px; margin-bottom: 14px; color: #116149; font-size: 11px; font-weight: 800; }
.detail-band dl { margin: 0; display: grid; gap: 10px; }
.detail-band dl div { display: grid; grid-template-columns: 90px minmax(0, 1fr); gap: 12px; }
.detail-band dt { color: #74807b; font-size: 10px; }
.detail-band dd { margin: 0; color: #29332f; font-size: 11px; overflow-wrap: anywhere; }
.reason-band p { margin: 0; padding: 12px; border-left: 3px solid #d4dfda; background: white; color: #34413b; font-size: 12px; line-height: 1.7; }
.review-actions { padding: 12px 22px; border-top: 1px solid #d9dfdb; background: white; }
.review-actions label { display: block; margin: 0 auto 6px; width: min(720px, 100%); color: #59655f; font-size: 9px; }
.review-actions textarea { display: block; width: min(720px, 100%); min-height: 48px; max-height: 90px; margin: 0 auto 8px; resize: none; padding: 8px 10px; border: 1px solid #c8d1cc; border-radius: 5px; outline: 0; line-height: 1.45; }
.review-actions textarea:focus { border-color: #116149; box-shadow: 0 0 0 3px #e4efea; }
.review-actions > div:not(.review-complete) { width: min(720px, 100%); margin: 0 auto; display: flex; justify-content: flex-end; gap: 8px; }
.review-actions button { min-height: 36px; display: flex; align-items: center; gap: 7px; padding: 0 12px; border-radius: 5px; cursor: pointer; font-size: 11px; }
.reject-button { border: 1px solid #d5b2aa; background: white; color: #92483b; }
.approve-button { border: 1px solid #116149; background: #116149; color: white; }
.review-actions button:disabled { opacity: .6; cursor: wait; }
.review-complete { width: min(720px, 100%); min-height: 42px; margin: 0 auto; display: flex; align-items: center; gap: 8px; color: #59655f; font-size: 11px; }
.refund-empty { display: flex; flex-direction: column; align-items: center; justify-content: center; color: #6f7b76; }
.refund-empty h2 { margin: 14px 0 6px; color: #26312c; font-size: 18px; }
.refund-empty p { margin: 0; font-size: 11px; }
.spin { animation: spin .9s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (max-width: 950px) { .refund-content { grid-template-columns: minmax(270px, 320px) minmax(0, 1fr); } }
@media (max-width: 760px) {
  .refund-workspace { grid-column: 1; grid-template-rows: 88px auto minmax(0, 1fr); }
  .refund-header { padding: 0 12px 0 55px; }
  .refund-header > div:first-child > span, .header-summary { display: none; }
  .refund-header > button { width: 36px; padding: 0; justify-content: center; font-size: 0; }
  .refund-content { grid-template-columns: 1fr; }
  .refund-queue { display: none; }
  .detail-header { padding: 0 14px; }
  .detail-band { padding: 18px 16px; }
  .review-actions { padding: 10px; }
}
</style>
