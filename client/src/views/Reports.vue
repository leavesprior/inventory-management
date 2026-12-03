<template>
  <div class="reports">
    <div class="page-header">
      <h2>{{ t('reports.title') }}</h2>
      <p>{{ t('reports.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else-if="!monthlyData.length" class="card empty">{{ t('reports.noData') }}</div>
    <div v-else>
      <!-- Quarterly Performance -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('reports.quarterlyPerformance') }}</h3>
        </div>
        <div class="table-container">
          <table class="reports-table">
            <thead>
              <tr>
                <th>{{ t('reports.table.quarter') }}</th>
                <th>{{ t('reports.table.totalOrders') }}</th>
                <th>{{ t('reports.table.totalRevenue') }}</th>
                <th>{{ t('reports.table.avgOrderValue') }}</th>
                <th>{{ t('reports.table.fulfillmentRate') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="q in quarterlyData" :key="q.quarter">
                <td><strong>{{ q.quarter }}</strong></td>
                <td>{{ q.total_orders.toLocaleString() }}</td>
                <td>{{ money(q.total_revenue) }}</td>
                <td>{{ money(q.avg_order_value) }}</td>
                <td>
                  <!-- null when the Order Status filter is set: the rate would only echo the filter. -->
                  <span v-if="q.fulfillment_rate === null" class="muted">{{ t('reports.notApplicable') }}</span>
                  <span v-else :class="['badge', fulfillmentClass(q.fulfillment_rate)]">{{ q.fulfillment_rate }}%</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Monthly Trends Chart -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('reports.monthlyRevenueTrend') }}</h3>
        </div>
        <div class="chart-container">
          <div class="bar-chart">
            <div v-for="m in monthRows" :key="m.month" class="bar-wrapper">
              <div class="bar-container">
                <div class="bar" :style="{ height: m.barHeight + 'px' }" :title="money(m.revenue)"></div>
              </div>
              <div class="bar-label">{{ m.label }}</div>
            </div>
          </div>
        </div>
      </div>

      <!-- Month-over-Month Comparison -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('reports.monthOverMonth') }}</h3>
        </div>
        <div class="table-container">
          <table class="reports-table">
            <thead>
              <tr>
                <th>{{ t('reports.table.month') }}</th>
                <th>{{ t('reports.table.orders') }}</th>
                <th>{{ t('reports.table.revenue') }}</th>
                <th>{{ t('reports.table.change') }}</th>
                <th>{{ t('reports.table.growthRate') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="m in monthRows" :key="m.month">
                <td><strong>{{ m.label }}</strong></td>
                <td>{{ m.order_count.toLocaleString() }}</td>
                <td>{{ money(m.revenue) }}</td>
                <td>
                  <span v-if="m.change !== null" :class="changeClass(m.change)">{{ signedMoney(m.change) }}</span>
                  <span v-else>-</span>
                </td>
                <td>
                  <span v-if="m.change !== null" :class="changeClass(m.change)">{{ m.growth }}</span>
                  <span v-else>-</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Summary Stats (for the filtered period, so no "YTD" claim) -->
      <div class="stats-grid">
        <div class="stat-card">
          <div class="stat-label">{{ t('reports.summary.totalRevenue') }}</div>
          <div class="stat-value">{{ money(totalRevenue) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('reports.summary.avgMonthlyRevenue') }}</div>
          <div class="stat-value">{{ money(avgMonthlyRevenue) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('reports.summary.totalOrders') }}</div>
          <div class="stat-value">{{ totalOrders.toLocaleString() }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('reports.summary.bestQuarter') }}</div>
          <div class="stat-value">{{ bestQuarter || '-' }}</div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, watch, onMounted } from 'vue'
import { api } from '../api'
import { useFilters } from '../composables/useFilters'
import { useI18n } from '../composables/useI18n'
import { formatCurrencyWithDecimals } from '../utils/currency'

const MONTH_KEYS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec']
const MAX_BAR_HEIGHT = 200 // px, matches .bar-container

export default {
  name: 'Reports',
  setup() {
    const { t, currentCurrency } = useI18n()
    const { selectedPeriod, selectedLocation, selectedCategory, selectedStatus, getCurrentFilters } = useFilters()

    const loading = ref(true)
    const error = ref(null)
    const quarterlyData = ref([])
    const monthlyData = ref([])

    // Filters can change faster than responses return; only the latest request may update the page.
    let requestSeq = 0
    const loadData = async () => {
      const seq = ++requestSeq
      try {
        loading.value = true
        error.value = null
        const filters = getCurrentFilters()
        const [quarterly, monthly] = await Promise.all([
          api.getQuarterlyReports(filters),
          api.getMonthlyTrends(filters)
        ])
        if (seq !== requestSeq) return
        quarterlyData.value = quarterly
        monthlyData.value = monthly
      } catch (err) {
        if (seq !== requestSeq) return
        error.value = t('common.error') + ': ' + err.message
        console.error('Failed to load reports:', err)
      } finally {
        if (seq === requestSeq) loading.value = false
      }
    }

    // Amounts arrive in USD; formatCurrencyWithDecimals converts to yen when the locale is Japanese.
    const money = (usd) => formatCurrencyWithDecimals(usd, currentCurrency.value, currentCurrency.value === 'JPY' ? 0 : 2)
    const signedMoney = (usd) => (usd > 0 ? '+' : usd < 0 ? '-' : '') + money(Math.abs(usd))

    // 'YYYY-MM' -> localized 'Jan 2025'; anything malformed is shown as-is rather than crashing.
    const formatMonth = (monthStr) => {
      const [year, month] = (monthStr || '').split('-')
      const index = parseInt(month, 10) - 1
      if (!year || isNaN(index) || index < 0 || index > 11) return monthStr
      return `${t('months.' + MONTH_KEYS[index])} ${year}`
    }

    // The max is computed once per data change, not once per bar per render.
    const maxRevenue = computed(() => Math.max(0, ...monthlyData.value.map(m => m.revenue)))

    // One pass builds every per-month display value the template needs.
    const monthRows = computed(() => monthlyData.value.map((m, i) => {
      const prev = i > 0 ? monthlyData.value[i - 1].revenue : null
      const change = prev === null ? null : m.revenue - prev
      let growth = null
      if (prev !== null) {
        if (prev === 0) {
          growth = t('reports.notApplicable')
        } else {
          const rate = (change / prev) * 100
          growth = (rate > 0 ? '+' : '') + rate.toFixed(1) + '%'
        }
      }
      return {
        ...m,
        label: formatMonth(m.month),
        barHeight: maxRevenue.value ? (m.revenue / maxRevenue.value) * MAX_BAR_HEIGHT : 0,
        change,
        growth
      }
    }))

    const totalRevenue = computed(() => monthlyData.value.reduce((sum, m) => sum + m.revenue, 0))
    const totalOrders = computed(() => monthlyData.value.reduce((sum, m) => sum + m.order_count, 0))
    const avgMonthlyRevenue = computed(() => monthlyData.value.length ? totalRevenue.value / monthlyData.value.length : 0)
    const bestQuarter = computed(() => quarterlyData.value.reduce(
      (best, q) => (!best || q.total_revenue > best.total_revenue ? q : best), null
    )?.quarter || '')

    const fulfillmentClass = (rate) => (rate >= 90 ? 'success' : rate >= 75 ? 'warning' : 'danger')
    const changeClass = (change) => (change > 0 ? 'positive-change' : change < 0 ? 'negative-change' : '')

    watch([selectedPeriod, selectedLocation, selectedCategory, selectedStatus], loadData)
    onMounted(loadData)

    return {
      t, loading, error, quarterlyData, monthlyData, monthRows,
      totalRevenue, totalOrders, avgMonthlyRevenue, bestQuarter,
      money, signedMoney, fulfillmentClass, changeClass
    }
  }
}
</script>

<style scoped>
.reports {
  padding: 0;
}

.card {
  background: white;
  border-radius: 12px;
  padding: 1.5rem;
  margin-bottom: 1.5rem;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
}

.card-header {
  margin-bottom: 1.5rem;
}

.card-title {
  font-size: 1.25rem;
  font-weight: 600;
  color: #0f172a;
  margin: 0;
}

.reports-table {
  width: 100%;
  border-collapse: collapse;
}

.reports-table th {
  background: #f8fafc;
  padding: 0.75rem;
  text-align: left;
  font-weight: 600;
  color: #64748b;
  border-bottom: 2px solid #e2e8f0;
}

.reports-table td {
  padding: 0.75rem;
  border-bottom: 1px solid #e2e8f0;
}

.reports-table tr:hover {
  background: #f8fafc;
}

.chart-container {
  padding: 2rem 1rem;
  min-height: 300px;
}

.bar-chart {
  display: flex;
  align-items: flex-end;
  justify-content: space-around;
  height: 250px;
  gap: 0.5rem;
}

.bar-wrapper {
  display: flex;
  flex-direction: column;
  align-items: center;
  flex: 1;
  max-width: 80px;
}

.bar-container {
  height: 200px;
  display: flex;
  align-items: flex-end;
  width: 100%;
}

.bar {
  width: 100%;
  background: linear-gradient(to top, #3b82f6, #60a5fa);
  border-radius: 4px 4px 0 0;
  transition: all 0.3s;
  cursor: pointer;
}

.bar:hover {
  background: linear-gradient(to top, #2563eb, #3b82f6);
}

.bar-label {
  margin-top: 0.5rem;
  font-size: 0.75rem;
  color: #64748b;
  text-align: center;
  transform: rotate(-45deg);
  white-space: nowrap;
  margin-top: 1.5rem;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
  gap: 1rem;
  margin-top: 1.5rem;
}

.stat-card {
  background: white;
  border-radius: 12px;
  padding: 1.5rem;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
  border-left: 4px solid #3b82f6;
}

.stat-label {
  font-size: 0.875rem;
  color: #64748b;
  margin-bottom: 0.5rem;
}

.stat-value {
  font-size: 1.875rem;
  font-weight: 700;
  color: #0f172a;
}

.badge {
  padding: 0.25rem 0.75rem;
  border-radius: 9999px;
  font-size: 0.875rem;
  font-weight: 500;
}

.badge.success {
  background: #dcfce7;
  color: #166534;
}

.badge.warning {
  background: #fef3c7;
  color: #92400e;
}

.badge.danger {
  background: #fee2e2;
  color: #991b1b;
}

.positive-change {
  color: #16a34a;
  font-weight: 600;
}

.negative-change {
  color: #dc2626;
  font-weight: 600;
}

.empty {
  color: #64748b;
  text-align: center;
}

.loading {
  text-align: center;
  padding: 3rem;
  color: #64748b;
}

.error {
  background: #fee2e2;
  color: #991b1b;
  padding: 1rem;
  border-radius: 8px;
  margin: 1rem 0;
}
.muted {
  color: #94a3b8;
}
</style>
