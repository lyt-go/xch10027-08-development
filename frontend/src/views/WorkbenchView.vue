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
    <!-- 跨模块数据看板: 仅特定模块展示 -->
    <div v-if="meta.key === 'station_register'" class="dashboard-panel">
      <h3 class="dash-title">海洋监测数据看板</h3>
      <div class="cross-chain-grid">
        <article class="chain-card" v-for="(chain, idx) in stationChains" :key="idx">
          <strong class="chain-label">{{ chain.label }}</strong>
          <span class="chain-value">{{ chain.value }}</span>
          <span class="chain-detail">{{ chain.detail }}</span>
        </article>
      </div>
    </div>
    <!-- 赤潮预警面板 -->
    <div v-if="meta.key === 'red_tide_alert'" class="redtide-panel">
      <h3 class="dash-title">赤潮预警实时状态</h3>
      <div class="redtide-header-bar">
        <div class="risk-badge" :class="redTideRisk">
          <span>总体风险: <strong>{{ redTideRisk === 'high' ? '高' : redTideRisk === 'medium' ? '中' : '低' }}</strong></span>
        </div>
        <span>活跃预警: <strong>{{ redTideData?.active_count ?? 0 }}</strong> / 总数: <strong>{{ redTideData?.total_alerts ?? 0 }}</strong></span>
      </div>
      <div v-if="redTideData?.risk_areas?.length" class="redtide-list">
        <article v-for="(area, idx) in redTideData.risk_areas" :key="idx" class="redtide-card" :class="area.severity === '严重' ? 'severe' : 'warning'">
          <div class="rt-area">
            <strong>{{ area.area }}</strong>
            <span class="rt-severity">{{ area.severity }}</span>
          </div>
          <span>藻种: {{ area.species }} | 密度: {{ area.density }}</span>
          <span>面积: {{ area.area_km2 }} | 持续: {{ area.days }}天</span>
          <span>水质记录: {{ area.quality_records }} | 营养盐: {{ area.nutrient_records }}</span>
        </article>
      </div>
    </div>
    <!-- 站点地图面板 -->
    <div v-if="meta.key === 'station_register'" class="station-map-panel">
      <h3 class="dash-title">监测站点分布地图</h3>
      <div class="station-map-grid">
        <article v-for="station in stationMapData?.stations" :key="station.station_id" class="station-card" :class="station.status === '运行中' ? 'active' : station.status === '已建站' ? 'built' : 'pending'">
          <div class="station-card-head">
            <strong>{{ station.station_name }}</strong>
            <span class="station-status-tag">{{ station.status }}</span>
          </div>
          <span class="station-coords">{{ station.coords || '未设置坐标' }}</span>
          <span>{{ station.sea_area }} | {{ station.station_type }}</span>
          <div class="station-data-grid">
            <span>水质: {{ station.water_quality }}</span>
            <span>营养盐: {{ station.nutrient }}</span>
            <span>海流: {{ station.current }}</span>
            <span>海气: {{ station.meteo }}</span>
            <span>设备: {{ station.equipment }}</span>
            <span>浮游: {{ station.plankton }}</span>
            <span>底栖: {{ station.benthos }}</span>
            <span>沉积: {{ station.sediment }}</span>
          </div>
          <span class="data-complete">数据完备度: {{ station.data_completeness }}</span>
          <span v-if="station.red_tide_risk" class="red-tide-warn">赤潮风险</span>
        </article>
      </div>
    </div>
    <!-- 联合签认待办面板：未确认的分界材料作为待办可查 -->
    <div v-if="meta.key === 'joint_signoff'" class="signoff-panel">
      <h3 class="dash-title">交界水域联合签认待办</h3>
      <div class="signoff-grid">
        <article v-for="row in rows" :key="String(row.id)" class="signoff-card">
          <div class="signoff-head">
            <strong>{{ row.凭据编号 }}</strong>
            <span class="signoff-scope">{{ row.污染事件 }} · {{ row.交界水域 }}</span>
            <span class="signoff-status">{{ row.status }}</span>
          </div>
          <div class="segment-chips">
            <span
              v-for="seg in segmentsOf(row)"
              :key="String(seg.分段编号)"
              class="segment-chip"
              :class="segmentClass(seg)"
              :title="`取样点：${seg.取样点 || '—'}；授权：${seg.授权起 || '?'}~${seg.授权止 || '?'}`"
            >
              {{ seg.分段编号 }} · {{ seg.责任站 }} · {{ seg.状态 }}
            </span>
          </div>
          <div class="todo-line">
            <span class="todo-label">待办：</span>
            <span v-if="!todosOf(row).length" class="todo-none">无</span>
            <span v-for="todo in todosOf(row)" :key="todo" class="cross-link-tag">{{ todo }}</span>
          </div>
        </article>
      </div>
    </div>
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
    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form><div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>跨模块链接</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="cross-links-cell"><span class="cross-link-tag" v-for="(link, lk) in extractCrossLinks(row)" :key="String(lk)">{{ link }}</span></td>
          <td class="row-actions">
            <button
              v-for="action in rowActions(row)"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              class="link"
              type="button"
              :data-testid="`detail-${row.id}`"
              @click="openDetail(row)"
            >
              详情
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 3" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>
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

    <div v-if="detail" class="modal-backdrop" data-testid="detail-modal">
      <div class="modal detail-modal">
        <h3>{{ meta.entity }}详情 #{{ detail.id }}</h3>
        <dl class="detail-grid">
          <template v-for="item in detailPrimitives" :key="item.key">
            <dt>{{ item.key }}</dt>
            <dd>{{ item.value }}</dd>
          </template>
        </dl>
        <section v-if="correctionApplication" class="detail-section">
          <h4>改辖区申请</h4>
          <p>
            申请编号：{{ correctionApplication.申请编号 }}（{{ correctionApplication.状态 }}）
            <span v-if="correctionApplication.移交分段?.length">
              移交分段：{{ correctionApplication.移交分段.join('、') }}
            </span>
          </p>
          <p class="detail-muted">{{ correctionApplication.说明 }}</p>
        </section>
        <section v-if="correctionDone" class="detail-section">
          <h4>辖区更正</h4>
          <p>办理时点：{{ correctionDone.时点 }}　申请编号：{{ correctionDone.申请编号 }}</p>
          <p class="detail-muted">{{ correctionDone.说明 }}</p>
        </section>
        <section v-if="detailSegments.length" class="detail-section">
          <h4>分段签认</h4>
          <table class="data-table segment-table">
            <thead>
              <tr>
                <th>分段编号</th><th>责任站</th><th>勘验人</th><th>取样点</th>
                <th>签字人</th><th>授权窗口</th><th>签字时点</th><th>授权核验</th><th>状态</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="seg in detailSegments" :key="String(seg.分段编号)">
                <td>{{ seg.分段编号 }}</td>
                <td>{{ seg.责任站 }}</td>
                <td>{{ seg.勘验人 || '—' }}</td>
                <td>{{ seg.取样点 || '—' }}</td>
                <td>{{ seg.签字人 || '—' }}</td>
                <td>{{ seg.授权起 }}~{{ seg.授权止 }}</td>
                <td>{{ seg.签字时点 || '—' }}</td>
                <td>{{ seg.授权核验 || '—' }}</td>
                <td>{{ seg.状态 }}</td>
              </tr>
            </tbody>
          </table>
          <div v-if="signHistory.length" class="history-block">
            <h5>签认历史（签字与授权时点可分别查证）</h5>
            <p v-for="(h, idx) in signHistory" :key="idx" class="detail-muted">
              {{ h.分段编号 }}：{{ h.签字站 }} {{ h.签字人 }} 签于 {{ h.签字时点 }}（授权 {{ h.授权起 }}~{{ h.授权止 }}，{{ h.授权核验 }}）
            </p>
          </div>
        </section>
        <section v-if="snapshotSegments.length" class="detail-section">
          <h4>原签认（辖区更正前留痕 · {{ snapshotMeta.时点 }}）</h4>
          <table class="data-table segment-table">
            <thead>
              <tr>
                <th>分段编号</th><th>责任站</th><th>取样点</th>
                <th>签字人</th><th>签字时点</th><th>授权核验</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="seg in snapshotSegments" :key="String(seg.分段编号)">
                <td>{{ seg.分段编号 }}</td>
                <td>{{ seg.责任站 }}</td>
                <td>{{ seg.取样点 || '—' }}</td>
                <td>{{ seg.签字人 || '—' }}</td>
                <td>{{ seg.签字时点 || '—' }}</td>
                <td>{{ seg.授权核验 || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </section>
        <section v-if="verdict" class="detail-section">
          <h4>联合签认核验</h4>
          <div class="verdict" :class="verdict.可用于报告 ? 'ok' : 'blocked'">
            <p class="verdict-summary">{{ verdict.结论摘要 }}</p>
            <p>
              可用于报告：{{ verdict.可用于报告 ? '是' : '否' }}
              原签认可办结：{{ verdict.原签认可办结 ? '是' : '否' }}
              可续办对象：{{ verdict.可续办对象 || '—' }}
            </p>
            <ul class="verdict-list">
              <li v-for="check in verdict.分段核验 || []" :key="String(check.分段编号)">
                {{ check.分段编号 }}（{{ check.责任站 }}）：{{ check.结论 }}
                <template v-if="check.后续签认方">→ 后续签认方：{{ check.后续签认方 }}</template>
              </li>
            </ul>
            <p>
              待办：
              <span v-if="!(verdict.待办 || []).length">无</span>
              <span v-for="todo in verdict.待办 || []" :key="todo" class="cross-link-tag">{{ todo }}</span>
            </p>
          </div>
        </section>
        <div class="page-actions">
          <button class="btn" type="button" data-testid="close-detail" @click="closeDetail">关闭</button>
        </div>
      </div>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="noticeMessage" class="notice-text">{{ noticeMessage }}</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'

import { useWorkbench } from '@/composables/useWorkbench'

const props = defineProps<{ moduleKey: string }>()

const {
  meta,
  rows,
  total,
  errorMessage,
  noticeMessage,
  filters,
  filterFields,
  showCreate,
  creating,
  createValues,
  detail,
  stationMapData,
  redTideData,
  redTideRisk,
  stats,
  stationChains,
  statusSummary,
  extractCrossLinks,
  resetFilters,
  exportRows,
  openCreate,
  submitCreate,
  runAction,
  rowActions,
  openDetail,
  closeDetail,
  reload,
} = useWorkbench(props.moduleKey)

type Segment = Record<string, any>

/** 联合签认面板与详情弹窗用的安全取值辅助 */
function segmentsOf(row: Record<string, any> | null): Segment[] {
  const value = row?.分段签认
  return Array.isArray(value) ? (value as Segment[]) : []
}

function todosOf(row: Record<string, any> | null): string[] {
  const value = row?._待办
  return Array.isArray(value) ? (value as string[]) : []
}

function segmentClass(seg: Segment): string {
  if (seg.状态 === '已签认') return seg.授权核验 === '授权内' ? 'valid' : 'invalid'
  if (seg.状态 === '待移交' || seg.状态 === '移交待签') return 'transfer'
  return 'pending'
}

const COMPLEX_DETAIL_KEYS = new Set(['分段签认', '原签认快照', '改辖区申请', '辖区更正'])

const detailPrimitives = computed(() => {
  if (!detail.value) return []
  return Object.entries(detail.value)
    .filter(([key, value]) =>
      !key.startsWith('_') &&
      !COMPLEX_DETAIL_KEYS.has(key) &&
      (value === null || value === undefined || typeof value !== 'object'))
    .map(([key, value]) => ({ key, value: value ?? '—' }))
})

const detailSegments = computed(() => segmentsOf(detail.value))

const signHistory = computed(() => {
  const history: Segment[] = []
  for (const seg of detailSegments.value) {
    const items = Array.isArray(seg.签认历史) ? seg.签认历史 : []
    for (const item of items) history.push({ ...item, 分段编号: seg.分段编号 })
  }
  return history
})

const snapshotMeta = computed(() => (detail.value?.原签认快照 as Record<string, any>) ?? {})

const snapshotSegments = computed(() => {
  const value = snapshotMeta.value?.分段
  return Array.isArray(value) ? (value as Segment[]) : []
})

const correctionApplication = computed(
  () => (detail.value?.改辖区申请 as Record<string, any>) ?? null,
)

const correctionDone = computed(
  () => (detail.value?.辖区更正 as Record<string, any>) ?? null,
)

const verdict = computed(
  () =>
    ((detail.value?._核验 ?? detail.value?._joint_signoff) as Record<string, any>) ?? null,
)
</script>

<style scoped>
.dashboard-panel,
.redtide-panel,
.station-map-panel {
  background: linear-gradient(135deg, #e8f4fd 0%, #f0f8ff 100%);
  border: 1px solid #bdd7ee;
  border-radius: 8px;
  padding: 16px;
  margin-bottom: 16px;
}
.dash-title {
  margin: 0 0 12px;
  font-size: 15px;
  color: #1a5276;
  border-bottom: 2px solid #3498db;
  padding-bottom: 6px;
}
.cross-chain-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 10px;
}
.chain-card {
  background: #fff;
  border-radius: 6px;
  padding: 10px 12px;
  border-left: 3px solid #3498db;
}
.chain-label {
  font-size: 13px;
  color: #555;
}
.chain-value {
  display: block;
  font-size: 20px;
  font-weight: 700;
  color: #1a5276;
  margin: 4px 0;
}
.chain-detail {
  font-size: 11px;
  color: #888;
}
.redtide-header-bar {
  display: flex;
  gap: 16px;
  margin-bottom: 10px;
  align-items: center;
}
.risk-badge {
  padding: 4px 12px;
  border-radius: 4px;
  font-size: 13px;
}
.risk-badge.high { background: #fde8e8; color: #c0392b; border: 1px solid #e74c3c; }
.risk-badge.medium { background: #fef5e7; color: #e67e22; border: 1px solid #f39c12; }
.risk-badge.low { background: #e8f8f0; color: #27ae60; border: 1px solid #2ecc71; }
.redtide-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 8px;
}
.redtide-card {
  background: #fff;
  border-radius: 5px;
  padding: 10px;
  font-size: 12px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.redtide-card.severe { border-left: 3px solid #e74c3c; }
.redtide-card.warning { border-left: 3px solid #f39c12; }
.rt-area { display: flex; justify-content: space-between; }
.rt-severity { font-size: 11px; padding: 1px 6px; border-radius: 3px; }
.severe .rt-severity { background: #fde8e8; color: #c0392b; }
.warning .rt-severity { background: #fef5e7; color: #e67e22; }
.station-map-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px;
}
.station-card {
  background: #fff;
  border-radius: 6px;
  padding: 10px;
  font-size: 12px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.station-card.active { border-left: 3px solid #27ae60; }
.station-card.built { border-left: 3px solid #3498db; }
.station-card.pending { border-left: 3px solid #95a5a6; }
.station-card-head { display: flex; justify-content: space-between; align-items: center; }
.station-status-tag {
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 3px;
}
.active .station-status-tag { background: #e8f8f0; color: #27ae60; }
.built .station-status-tag { background: #e8f4fd; color: #3498db; }
.pending .station-status-tag { background: #f5f5f5; color: #7f8c8d; }
.station-coords { color: #888; font-size: 11px; }
.station-data-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 2px 6px;
  font-size: 10px;
  color: #666;
}
.data-complete { color: #3498db; font-weight: 600; font-size: 11px; }
.red-tide-warn {
  background: #fde8e8;
  color: #c0392b;
  padding: 2px 6px;
  border-radius: 3px;
  font-size: 10px;
  display: inline-block;
  width: fit-content;
}
.cross-link-tag {
  display: inline-block;
  background: #e8f4fd;
  color: #2980b9;
  font-size: 10px;
  padding: 1px 5px;
  margin: 1px 2px;
  border-radius: 3px;
  white-space: nowrap;
}
/* 联合签认待办面板 */
.signoff-panel {
  background: linear-gradient(135deg, #fdf6e8 0%, #fef9f0 100%);
  border: 1px solid #eed9a8;
  border-radius: 8px;
  padding: 16px;
  margin-bottom: 16px;
}
.signoff-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: 10px;
}
.signoff-card {
  background: #fff;
  border-radius: 6px;
  padding: 10px 12px;
  border-left: 3px solid #e6a23c;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.signoff-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}
.signoff-scope {
  color: #666;
  font-size: 12px;
  flex: 1;
}
.signoff-status {
  font-size: 11px;
  background: #fdf0e0;
  color: #b9770e;
  padding: 1px 8px;
  border-radius: 3px;
}
.segment-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.segment-chip {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 3px;
  border: 1px solid #ddd;
}
.segment-chip.valid { background: #e8f8f0; color: #1e8449; border-color: #a9dfbf; }
.segment-chip.invalid { background: #fde8e8; color: #c0392b; border-color: #f5b7b1; }
.segment-chip.transfer { background: #fef5e7; color: #b9770e; border-color: #f8d78a; }
.segment-chip.pending { background: #f5f5f5; color: #7f8c8d; }
.todo-line {
  font-size: 12px;
  color: #555;
}
.todo-label { font-weight: 600; }
.todo-none { color: #27ae60; }
/* 详情弹窗 */
.detail-modal {
  max-width: 860px;
  width: 92%;
  max-height: 86vh;
  overflow-y: auto;
}
.detail-grid {
  display: grid;
  grid-template-columns: 120px 1fr 120px 1fr;
  gap: 4px 10px;
  margin: 10px 0;
  font-size: 13px;
}
.detail-grid dt { color: #888; }
.detail-grid dd { margin: 0; word-break: break-all; }
.detail-section {
  border-top: 1px dashed #ddd;
  padding-top: 8px;
  margin-top: 8px;
}
.detail-section h4 {
  margin: 0 0 6px;
  font-size: 13px;
  color: #1a5276;
}
.detail-section h5 {
  margin: 8px 0 4px;
  font-size: 12px;
  color: #555;
}
.detail-muted { color: #888; font-size: 12px; margin: 2px 0; }
.segment-table { font-size: 12px; }
.segment-table th, .segment-table td { padding: 4px 6px; }
.history-block { margin-top: 6px; }
.verdict {
  border-radius: 6px;
  padding: 10px 12px;
  font-size: 12px;
}
.verdict.ok { background: #e8f8f0; border: 1px solid #a9dfbf; }
.verdict.blocked { background: #fef5e7; border: 1px solid #f8d78a; }
.verdict-summary { font-weight: 700; margin: 0 0 4px; }
.verdict p { margin: 3px 0; }
.verdict-list { margin: 4px 0; padding-left: 18px; }
.notice-text { color: #1e8449; }
.cross-links-cell {
  max-width: 180px;
  overflow: hidden;
}
.cross-links-cell .cross-link-tag {
  display: block;
  margin: 1px 0;
}
</style>