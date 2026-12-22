<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import UiButton from '../../components/UiButton.vue'
import {
  getLeadershipDiagnosis,
  getEnterprises,
  getLeadershipOverview,
  type LeadershipDiagnosis,
  type SegmentDiagnosis,
  type SegmentStatus,
  type EvidenceEnterprise,
  type LeadershipOverview,
} from '../../api/leadership'
import SegmentEvidence from './components/SegmentEvidence.vue'

const MARK_KEY = 'leadership.marked-segments'
const SEGMENT_COLORS = ['#5986fa', '#7ba0ff', '#4b6fd0', '#93b0ff', '#31508f']

function readMarked() {
  try {
    const raw = localStorage.getItem(MARK_KEY)
    const parsed: unknown = raw ? JSON.parse(raw) : []
    return new Set(Array.isArray(parsed) ? parsed.filter((item): item is string => typeof item === 'string') : [])
  } catch {
    return new Set<string>()
  }
}

const region = ref('')
const refresh = ref(0)
const diagnosis = ref<LeadershipDiagnosis>()
const activeId = ref<number>()
const error = ref('')
const loading = ref(true)
const directorySegment = ref('')
const directoryRegion = ref('')
const directory = ref<EvidenceEnterprise[]>([])
const directoryTotal = ref(0)
const directoryLoading = ref(false)
const directoryOpen = ref(false)
const segmentOptions = ['芯片设计', '晶圆制造', '半导体材料', '半导体设备', '先进封装']
const overview = ref<LeadershipOverview>()
const onlyMarked = ref(false)
const marked = ref<Set<string>>(readMarked())

const leading = computed(() => diagnosis.value?.segments.reduce<SegmentDiagnosis | undefined>(
  (best, item) => !best || item.count > best.count ? item : best, undefined,
))

const rank: Record<SegmentStatus, number> = { missing: 0, weak: 1, no_data: 2, covered: 3 }
const sortedShortages = computed(() => [...(diagnosis.value?.shortages ?? [])]
  .sort((a, b) => rank[a.status] - rank[b.status] || a.count - b.count))
const missingCount = computed(() => sortedShortages.value.filter(item => item.status === 'missing').length)

const visibleSegments = computed(() => {
  const list = diagnosis.value?.segments ?? []
  return onlyMarked.value ? list.filter(item => marked.value.has(item.segment)) : list
})

const structure = computed(() => {
  const data = diagnosis.value
  if (!data?.total) return []
  const parts = data.segments.map((item, index) => ({
    key: item.segment,
    label: item.segment,
    count: item.count,
    ratio: item.ratio ?? 0,
    color: SEGMENT_COLORS[index % SEGMENT_COLORS.length],
  }))
  if (data.unclassified_count > 0) {
    parts.push({
      key: '__unclassified',
      label: '未匹配环节',
      count: data.unclassified_count,
      ratio: data.unclassified_count / data.total,
      color: '#4b515b',
    })
  }
  return parts.filter(part => part.count > 0)
})

const structureSummary = computed(() => structure.value
  .map(part => `${part.label} ${part.count} 家，占 ${percent.format(part.ratio)}`)
  .join('；'))

const concentrationNote = computed(() => {
  const top = leading.value
  if (!top || !diagnosis.value?.total || !top.ratio) return ''
  return top.ratio >= 0.5
    ? `样本集中在${top.segment}（${percent.format(top.ratio)}），其余环节样本偏少。该结构只反映名录样本，不代表产业实际规模。`
    : ''
})

const regionChoices = computed(() => [...(overview.value?.regions ?? [])]
  .sort((a, b) => b.count - a.count)
  .map(item => ({ value: item.region, label: regionLabel(item.region), count: item.count })))

const labels: Record<SegmentStatus, string> = {
  covered: '达到阈值',
  missing: '样本未覆盖',
  weak: '覆盖偏薄',
  no_data: '暂无样本',
}
const percent = new Intl.NumberFormat('zh-CN', { style: 'percent', maximumFractionDigits: 2 })

function regionLabel(value: string) {
  const name = value.replace(/^浙江省/, '')
  if (name === '杭州市') return '杭州市（含下辖区）'
  if (name.startsWith('杭州市')) return `杭州·${name.slice(3)}`
  return name
}

function priorityOf(status: SegmentStatus) {
  return status === 'missing' ? '高优先级' : status === 'weak' ? '中优先级' : labels[status]
}

function evidenceText(item: SegmentDiagnosis) {
  const counts = `${item.evidence.enterprise_count} / ${item.evidence.sample_count} 家`
  return item.status === 'missing'
    ? `${counts}，环节字典中有此环节，当前范围的样本未覆盖。`
    : `${counts}，占 ${percent.format(item.ratio ?? 0)}，低于 ${item.evidence.threshold_percent}% 阈值。`
}

function toggleEvidence(id: number) {
  activeId.value = activeId.value === id ? undefined : id
}

function toggleMark(segment: string) {
  const next = new Set(marked.value)
  next.has(segment) ? next.delete(segment) : next.add(segment)
  marked.value = next
}

watch(marked, value => {
  try {
    localStorage.setItem(MARK_KEY, JSON.stringify([...value]))
  } catch {
    // 浏览器禁用本地存储时只在本次会话内保留标记
  }
}, { deep: true })

watch([region, refresh], async ([selectedRegion], _, onCleanup) => {
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  loading.value = true
  diagnosis.value = undefined
  activeId.value = undefined
  error.value = ''
  try {
    const result = await getLeadershipDiagnosis(selectedRegion, controller.signal)
    if (!controller.signal.aborted) diagnosis.value = result
  } catch (failure) {
    if (!controller.signal.aborted) {
      error.value = failure instanceof Error ? failure.message : '无法读取短板诊断'
    }
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}, { immediate: true })

watch([directoryOpen, directorySegment, directoryRegion], async ([open]) => {
  if (!open) return
  directoryLoading.value = true
  try {
    const data = await getEnterprises({ segment: directorySegment.value, region: directoryRegion.value }, 1)
    directory.value = data.items
    directoryTotal.value = data.total
  } catch {
    directory.value = []
  } finally {
    directoryLoading.value = false
  }
})

async function loadOverview() {
  try {
    overview.value = await getLeadershipOverview()
  } catch {
    overview.value = undefined
  }
}
watch(refresh, loadOverview, { immediate: true })

const activeSegment = ref('')
const segmentEnterprises = ref<EvidenceEnterprise[]>([])
const segmentLoading = ref(false)

async function openSegment(item: SegmentDiagnosis) {
  if (activeSegment.value === item.segment) { activeSegment.value = ''; return }
  activeSegment.value = item.segment
  segmentLoading.value = true
  try {
    const data = await getEnterprises({ segment: item.segment }, 1)
    segmentEnterprises.value = data.items
  } catch {
    segmentEnterprises.value = []
  } finally {
    segmentLoading.value = false
  }
}

function stamp() {
  return new Date().toLocaleString('zh-CN', { hour12: false })
}

function exportReport() {
  const d = diagnosis.value
  if (!d) return
  const pct = (r: number | null) => (r == null ? '—' : `${(r * 100).toFixed(1)}%`)
  const focus = d.segments.filter(item => marked.value.has(item.segment)).map(item => item.segment)
  const lines = [
    '# 产业链短板诊断报告', '',
    `- 生成时间：${stamp()}`,
    `- 统计范围：${d.region ? regionLabel(d.region) : '全部样本'}`,
    `- 样本企业：${d.total} 家　已覆盖环节：${d.covered_count}/${d.segments.length}　短板环节：${d.shortages.length} 个（完全缺失 ${missingCount.value} 个）`,
    `- 判定阈值：环节样本占比低于 ${d.threshold_percent}% 记为覆盖偏薄，为 0 记为样本未覆盖`,
    `- 关注环节：${focus.length ? focus.join('、') : '未标记'}`, '',
    '## 环节覆盖',
    ...d.segments.map(s => `- ${s.segment}：${s.count} 家（${pct(s.ratio)}，${labels[s.status]}）`),
    `- 未匹配环节：${d.unclassified_count} 家`, '',
    '## 短板清单',
    ...sortedShortages.value.map(s => `- [${priorityOf(s.status)}] ${s.segment}：${s.count} 家（${pct(s.ratio)}）`),
    ...(d.shortages.length ? ['', '## 补链建议'] : []),
    ...sortedShortages.value.map(s => `- ${s.segment}：${s.recommendation}`), '',
    '## 潜在配套缺口',
    ...(d.support_gaps.length
      ? d.support_gaps.map(g => `- ${g.demand_segment} → ${g.supply_segment}：${g.recommendation}`)
      : ['- 当前样本未触发配套缺口筛查规则']), '',
    '## 数据与资源',
    ...(overview.value
      ? [
        `- 企业 ${overview.value.data_quality.enterprise_count} 家，政策 ${overview.value.data_quality.policy_count} 条，环节 ${overview.value.data_quality.segment_count} 个`,
        `- 有来源记录比例 ${(overview.value.data_quality.with_source_ratio * 100).toFixed(1)}%`,
      ]
      : ['- 概览数据暂不可用']), '',
    '> 数据取自企业名录与环节字典，结论为样本覆盖判断，需结合外部数据与实地核验。',
  ]
  const blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a'); a.href = url; a.download = '产业链短板诊断报告.md'; a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function exportSegmentsCsv() {
  const d = diagnosis.value
  if (!d) return
  const cell = (value: string | number) => `"${String(value).replace(/"/g, '""')}"`
  const rows = [
    ['环节', '企业数', '样本数', '占比', '状态', '判定阈值', '补链建议'],
    ...d.segments.map(item => [
      item.segment,
      item.count,
      d.total,
      item.ratio == null ? '' : `${(item.ratio * 100).toFixed(2)}%`,
      labels[item.status],
      `${d.threshold_percent}%`,
      item.recommendation ?? '',
    ]),
  ]
  const csv = rows.map(row => row.map(cell).join(',')).join('\r\n')
  const blob = new Blob([`\ufeff${csv}`], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a'); a.href = url; a.download = '产业链环节覆盖清单.csv'; a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
</script>

<template>
  <section class="leadership">
    <header class="heading">
      <div>
        <h1>决策领导看板</h1>
        <p>集成电路产业链短板与补链方向</p>
      </div>
      <div class="heading-side">
        <label class="scope">
          统计范围
          <select v-model="region" class="ui-field">
            <option value="">全部样本</option>
            <option v-for="item in regionChoices" :key="item.value" :value="item.value">{{ item.label }}（{{ item.count }} 家）</option>
          </select>
        </label>
        <button class="export-btn" @click="exportReport">导出诊断报告</button>
        <button class="export-btn secondary" @click="exportSegmentsCsv">导出环节清单</button>
      </div>
    </header>

    <p v-if="loading" class="state-panel" role="status" aria-live="polite">正在读取产业链诊断…</p>
    <div v-else-if="error" class="state-panel" role="alert">
      <p>无法读取产业链诊断。{{ error }}</p>
      <UiButton label="重新加载" @click="refresh++" />
    </div>
    <template v-else-if="diagnosis">
      <div v-if="!diagnosis.total" class="state-panel">
        <p role="status">当前统计范围暂无企业样本。请选择其他统计范围，或导入样本后重新加载。</p>
        <UiButton label="重新加载" @click="refresh++" />
      </div>
      <template v-else>
        <dl class="metrics" aria-label="样本概况">
          <div><dt>样本企业</dt><dd>{{ diagnosis.total }} <small>家</small></dd></div>
          <div><dt>已覆盖环节</dt><dd>{{ diagnosis.covered_count }} <small>/ {{ diagnosis.segments.length }}</small></dd></div>
          <div><dt>短板环节</dt><dd>{{ diagnosis.shortages.length }} <small>个 · 完全缺失 {{ missingCount }}</small></dd></div>
          <div>
            <dt>最高环节占比</dt>
            <dd v-if="leading?.count">{{ percent.format(leading.ratio ?? 0) }} <small>{{ leading.segment }}</small></dd>
            <dd v-else>—</dd>
          </div>
          <div><dt>未匹配环节</dt><dd>{{ diagnosis.unclassified_count }} <small>家</small></dd></div>
        </dl>

        <section class="panel structure" aria-labelledby="structure-heading">
          <h2 id="structure-heading">样本结构</h2>
          <p class="muted">按环节统计样本占比，用于判断样本是否集中在少数环节。占比只反映名录样本，不作为产业实际规模的结论。</p>
          <div class="structure-bar" role="img" :aria-label="structureSummary">
            <span
              v-for="part in structure"
              :key="part.key"
              :style="{ width: `${part.ratio * 100}%`, background: part.color }"
              :title="`${part.label} ${part.count} 家`"
            ></span>
          </div>
          <ul class="structure-legend">
            <li v-for="part in structure" :key="part.key">
              <i :style="{ background: part.color }"></i>
              <span>{{ part.label }}</span>
              <span class="muted">{{ part.count }} 家 · {{ percent.format(part.ratio) }}</span>
            </li>
          </ul>
          <p v-if="concentrationNote" class="muted note">{{ concentrationNote }}</p>
        </section>

        <div class="diagnosis-grid">
          <section class="panel coverage" aria-labelledby="coverage-heading">
            <h2 id="coverage-heading">产业链覆盖</h2>
            <p class="muted">环节占比低于 {{ diagnosis.threshold_percent }}% 标为覆盖偏薄。点击环节查看企业，点「☆」关注重点环节（已关注 {{ marked.size }} 个）。</p>
            <p v-if="diagnosis.unclassified_count" class="muted">
              {{ diagnosis.unclassified_count }} 家样本尚未匹配环节字典，计入样本总数。
            </p>
            <div class="panel-tools">
              <button
                class="filter-toggle"
                :class="{ active: onlyMarked }"
                :aria-pressed="onlyMarked"
                @click="onlyMarked = !onlyMarked"
              >只看关注（{{ marked.size }}）</button>
            </div>
            <p v-if="onlyMarked && !visibleSegments.length" class="muted">尚未关注任何环节。取消筛选后，在环节行右侧点击「☆ 关注」。</p>
            <ul v-else class="coverage-list">
              <li v-for="item in visibleSegments" :key="item.id" class="coverage-row" :class="{ active: activeSegment === item.segment, marked: marked.has(item.segment) }" @click="openSegment(item)">
                <div class="bar-label">
                  <span>{{ item.segment }}</span>
                  <span class="muted">{{ item.count }} 家 · {{ percent.format(item.ratio ?? 0) }}</span>
                </div>
                <div class="bar-track" aria-hidden="true">
                  <div class="bar-fill" :class="item.status" :style="{ width: `${(item.ratio ?? 0) * 100}%` }"></div>
                </div>
                <div class="row-meta">
                  <span v-if="item.status !== 'covered'" class="warning bar-status">{{ labels[item.status] }}</span>
                  <button class="mark-toggle" :class="{ marked: marked.has(item.segment) }" :aria-pressed="marked.has(item.segment)" @click.stop="toggleMark(item.segment)">{{ marked.has(item.segment) ? '★ 关注' : '☆ 关注' }}</button>
                </div>
                <div v-if="activeSegment === item.segment" class="segment-detail" @click.stop>
                  <p class="muted">{{ item.definition }}</p>
                  <p v-if="segmentLoading" class="muted">正在读取该环节企业…</p>
                  <div v-else class="table-scroll">
                    <table class="ui-table">
                      <thead><tr><th>企业</th><th>地域</th><th>规模</th></tr></thead>
                      <tbody><tr v-for="e in segmentEnterprises" :key="e.id"><td>{{ e.name }}</td><td>{{ e.region }}</td><td>{{ e.employee_scale || '待补充' }}</td></tr></tbody>
                    </table>
                  </div>
                  <div class="detail-actions">
                    <RouterLink class="action-link" :to="{ path: '/specialist', query: { target_segment: item.segment } }">在专员视图检索该环节 →</RouterLink>
                  </div>
                </div>
              </li>
            </ul>
          </section>

          <section class="panel" aria-labelledby="shortages-heading">
            <h2 id="shortages-heading">短板清单</h2>
            <p v-if="!sortedShortages.length" class="muted">当前样本未命中短板规则。</p>
            <p v-else class="muted">共 {{ sortedShortages.length }} 项，其中完全缺失 {{ missingCount }} 项，按严重程度排序。</p>
            <article v-for="item in sortedShortages" :key="item.id" class="shortage">
              <div class="shortage-title">
                <h3>{{ item.segment }}</h3>
                <span class="ui-tag" :class="item.status === 'missing' ? 'danger' : 'warning'">{{ priorityOf(item.status) }}</span>
                <button class="mark-toggle" :class="{ marked: marked.has(item.segment) }" :aria-pressed="marked.has(item.segment)" @click="toggleMark(item.segment)">{{ marked.has(item.segment) ? '★ 关注' : '☆ 关注' }}</button>
              </div>
              <p class="muted">{{ evidenceText(item) }}</p>
              <p>{{ item.recommendation }}</p>
              <div class="shortage-actions">
                <button
                  type="button"
                  class="evidence-toggle"
                  :aria-expanded="activeId === item.id"
                  :aria-controls="activeId === item.id ? `segment-evidence-${item.id}` : undefined"
                  @click="toggleEvidence(item.id)"
                >{{ activeId === item.id ? '收起数据依据' : '查看数据依据' }}</button>
                <RouterLink class="action-link" :to="{ path: '/planning', query: { segment: item.segment } }">转入补链方案 →</RouterLink>
              </div>
              <SegmentEvidence
                v-if="activeId === item.id"
                :id="`segment-evidence-${item.id}`"
                :scope="diagnosis"
                :segment="item"
                :key="item.id"
              />
            </article>
          </section>
        </div>

        <section class="panel support" aria-labelledby="support-heading">
          <h2 id="support-heading">潜在配套缺口</h2>
          <p class="muted">结合相关环节的样本覆盖情况筛查。工艺、产能和实际供需关系需进一步核验。</p>
          <p v-if="!diagnosis.support_gaps.length" class="muted">当前样本未触发配套缺口筛查规则。</p>
          <ul v-else class="support-list">
            <li v-for="gap in diagnosis.support_gaps" :key="`${gap.demand_segment}-${gap.supply_segment}`">
              <div class="shortage-title">
                <h3>{{ gap.demand_segment }} → {{ gap.supply_segment }}</h3>
                <span class="ui-tag warning">待核验</span>
              </div>
              <p class="muted">需求侧样本 {{ gap.demand_count }} 家，配套侧样本 {{ gap.supply_count }} 家（{{ labels[gap.supply_status] }}）。</p>
              <p>{{ gap.recommendation }}</p>
            </li>
          </ul>
        </section>

        <section class="panel overview" aria-labelledby="overview-heading">
          <h2 id="overview-heading">数据与资源概览</h2>
          <div class="overview-grid">
            <div class="ov-card">
              <h3>数据质量</h3>
              <p v-if="overview">企业 {{ overview.data_quality.enterprise_count }} 家 · 政策 {{ overview.data_quality.policy_count }} 条 · 环节 {{ overview.data_quality.segment_count }} 个</p>
              <p v-if="overview" class="muted">有来源比例 {{ Math.round(overview.data_quality.with_source_ratio * 100) }}%</p>
            </div>
            <div class="ov-card">
              <h3>资质结构</h3>
              <ul><li v-for="q in overview?.qualifications || []" :key="q.name">{{ q.name }} · {{ q.count }} 家</li></ul>
            </div>
            <div class="ov-card">
              <h3>政策概览</h3>
              <ul><li v-for="t in overview?.policy_types || []" :key="t.type">{{ t.type }} · {{ t.count }} 条</li></ul>
            </div>
            <div class="ov-card">
              <h3>地域分布</h3>
              <ul><li v-for="r in overview?.regions || []" :key="r.region">{{ regionLabel(r.region) }} · {{ r.count }} 家</li></ul>
            </div>
          </div>
        </section>

        <section class="panel directory" aria-labelledby="directory-heading">
          <div class="panel-head">
            <h2 id="directory-heading">企业名录</h2>
            <button class="directory-toggle" :aria-expanded="directoryOpen" @click="directoryOpen = !directoryOpen">{{ directoryOpen ? '收起' : '展开' }}</button>
          </div>
          <p class="muted">按环节 / 地域浏览企业样本，用于核对诊断所用的企业清单。</p>
          <div v-if="directoryOpen" class="directory-body">
            <div class="directory-filters">
              <select v-model="directorySegment" class="ui-field"><option value="">全部环节</option><option v-for="s in segmentOptions" :key="s" :value="s">{{ s }}</option></select>
              <select v-model="directoryRegion" class="ui-field"><option value="">全部地域</option><option v-for="r in regionChoices" :key="r.value" :value="r.value">{{ r.label }}</option></select>
            </div>
            <p class="muted">当前筛选共 {{ directoryTotal }} 家。</p>
            <p v-if="directoryLoading" class="muted">正在读取企业…</p>
            <div v-else class="table-scroll">
              <table class="ui-table">
                <thead><tr><th>企业</th><th>环节</th><th>地域</th><th>行业</th></tr></thead>
                <tbody>
                  <tr v-for="e in directory" :key="e.id"><td>{{ e.name }}</td><td>{{ e.chain_segment }}</td><td>{{ e.region }}</td><td>{{ e.industry_name }}</td></tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>
      </template>
    </template>
  </section>
</template>

<style scoped>
.leadership {
  max-width: 1440px;
  min-height: calc(100svh - 64px);
  margin: 0 auto;
  padding: clamp(104px, 10vw, 144px) max(var(--page-gutter), 4vw) var(--space-16);
}
.heading {
  display: flex;
  justify-content: space-between;
  align-items: end;
  gap: var(--space-6);
  margin-bottom: var(--space-8);
}
h1 { font-size: clamp(32px, 4.5vw, 56px); line-height: 1.12; margin-bottom: var(--space-3); }
h2 { font-size: var(--text-card); margin-bottom: var(--space-2); }
h3 { font-size: var(--text-base); }
.heading p, .scope, .muted { color: var(--color-muted); }
.scope { display: grid; gap: var(--space-2); min-width: 180px; }
.state-panel p { margin-bottom: var(--space-4); }
.metrics {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  margin: 0 0 var(--space-4);
  gap: 1px;
  background: var(--color-icon);
  border: 1px solid var(--color-icon);
}
.metrics > div { background: var(--color-surface); padding: var(--space-6); }
.metrics dt { color: var(--color-muted); }
.metrics dd { margin: var(--space-2) 0 0; font-size: clamp(24px, 3.4vw, 40px); font-variant-numeric: tabular-nums; }
.metrics small { font-size: var(--text-xs); color: var(--color-muted); display: block; margin-top: var(--space-1); }
.structure { margin-bottom: var(--space-4); }
.structure-bar { display: flex; gap: 1px; height: 14px; margin-top: var(--space-3); background: var(--color-icon); }
.structure-bar span { display: block; height: 100%; }
.structure-legend {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: var(--space-2) var(--space-4);
  list-style: none;
  padding: 0;
  margin: var(--space-4) 0 0;
}
.structure-legend li { display: flex; align-items: center; gap: var(--space-2); font-size: var(--text-sm); }
.structure-legend i { width: 8px; height: 8px; flex: none; }
.structure-legend span:nth-child(2) { flex: 1; }
.structure-legend span:last-child { font-variant-numeric: tabular-nums; }
.note { margin-top: var(--space-3); }
.diagnosis-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.17fr); gap: var(--space-4); }
.panel { background: var(--color-surface); border: 1px solid var(--color-icon); padding: var(--space-6); }
.panel-head { display: flex; align-items: baseline; justify-content: space-between; gap: var(--space-3); }
.panel-tools { display: flex; justify-content: flex-end; margin-top: var(--space-3); }
.filter-toggle { background: transparent; border: 1px solid var(--color-icon); color: var(--color-muted); padding: 4px 10px; font-size: var(--text-xs); }
.filter-toggle.active { color: #ffd198; border-color: #e8ad68; }
.coverage-list, .support-list { list-style: none; padding: 0; margin: var(--space-4) 0 0; }
.coverage-row + .coverage-row { margin-top: var(--space-4); }
.bar-label { display: flex; justify-content: space-between; gap: var(--space-2); }
.bar-track { height: 8px; background: var(--color-icon); margin-top: var(--space-2); }
.bar-fill { height: 100%; background: var(--color-blue); }
.bar-fill.weak { background: #e8ad68; }
.warning { color: #ffd198; }
.ui-tag.warning { background: #4a3a22; color: #ffd198; }
.ui-tag.danger { background: #4a2326; color: #ffb4b4; }
.bar-status { display: block; margin-top: var(--space-1); font-size: var(--text-xs); }
.coverage-row { cursor: pointer; border-radius: 4px; }
.coverage-row:hover { background: var(--color-surface-hover); }
.coverage-row.active { background: var(--color-surface-hover); }
.coverage-row.marked .bar-label > span:first-child { color: #ffd198; }
.row-meta { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); margin-top: var(--space-2); }
.mark-toggle { background: transparent; color: var(--color-muted); padding: 2px 8px; font-size: var(--text-xs); border: 1px solid var(--color-icon); }
.mark-toggle.marked { color: #ffd198; border-color: #e8ad68; }
.segment-detail { margin-top: var(--space-3); padding-top: var(--space-3); border-top: 1px solid var(--color-icon); }
.segment-detail .table-scroll { overflow-x: auto; }
.detail-actions { display: flex; flex-wrap: wrap; gap: var(--space-3); margin-top: var(--space-3); }
.heading-side { display: flex; flex-wrap: wrap; align-items: end; gap: var(--space-3); }
.export-btn { background: var(--color-blue); color: #fff; padding: 10px 16px; border: 0; cursor: pointer; }
.export-btn.secondary { background: transparent; border: 1px solid var(--color-icon); color: var(--color-muted); }
.shortage { padding-top: var(--space-4); margin-top: var(--space-4); border-top: 1px solid var(--color-icon); }
.shortage-title { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); }
.shortage p, .support-list p { margin-top: var(--space-2); line-height: 1.6; }
.shortage-actions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-4); margin-top: var(--space-2); }
.evidence-toggle {
  padding: var(--space-2) 0;
  margin-top: var(--space-1);
  background: transparent;
  color: #a9c2ff;
  text-decoration: underline;
  text-underline-offset: 4px;
}
.action-link { color: #a9c2ff; font-size: var(--text-sm); text-decoration: underline; text-underline-offset: 4px; }
.support { margin-top: var(--space-4); }
.support-list { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--space-4); }
.support-list li { border-top: 1px solid var(--color-icon); padding-top: var(--space-3); }
.directory { margin-top: var(--space-4); }
.directory-toggle { background: transparent; border: 1px solid var(--color-icon); color: var(--color-muted); padding: 4px 10px; font-size: var(--text-xs); }
.directory-body { margin-top: var(--space-3); }
.directory-filters { display: flex; flex-wrap: wrap; gap: var(--space-3); margin: var(--space-3) 0; }
.directory-filters .ui-field { width: auto; min-width: 200px; }
.directory .table-scroll { overflow-x: auto; }
.overview { margin-top: var(--space-4); }
.overview-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--space-4); margin-top: var(--space-4); }
.ov-card { border: 1px solid var(--color-icon); padding: var(--space-4); }
.ov-card h3 { color: var(--color-muted); font-size: var(--text-xs); text-transform: uppercase; letter-spacing: .05em; margin-bottom: var(--space-3); }
.ov-card ul { list-style: none; padding: 0; margin: 0; }
.ov-card li { padding: 4px 0; border-bottom: 1px solid var(--color-icon); font-size: var(--text-sm); }
.ov-card li:last-child { border-bottom: 0; }
@media (max-width: 1100px) {
  .heading { flex-direction: column; align-items: stretch; }
  .heading-side { align-items: end; }
}
@media (max-width: 900px) { .overview-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 700px) {
  .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 900px) {
  .diagnosis-grid { grid-template-columns: 1fr; }
  .support-list { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 560px) {
  .heading { align-items: stretch; flex-direction: column; }
  .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .metrics > div, .panel { padding: var(--space-4); }
  .support-list { grid-template-columns: 1fr; }
}
</style>
