<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="card budget-card">
        <div class="budget-row">
          <label for="budget" class="budget-label">{{ t('restocking.budget') }}</label>
          <span class="budget-value">{{ money(budget) }}</span>
        </div>
        <!-- The slider works in USD, the backend's unit; amounts are converted only for display. -->
        <input
          id="budget"
          v-model.number="budget"
          type="range"
          min="0"
          :max="sliderMax"
          :step="sliderStep"
          class="budget-slider"
          :disabled="sliderMax === 0"
        />
        <p class="budget-hint">{{ t('restocking.budgetHint', { max: money(maxUsefulBudget) }) }}</p>
      </div>

      <div class="stats-grid">
        <div class="stat-card info">
          <div class="stat-label">{{ t('restocking.totalCost') }}</div>
          <div class="stat-value">{{ money(recommendation.total_cost) }}</div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">{{ t('restocking.remaining') }}</div>
          <div class="stat-value">{{ money(recommendation.remaining_budget) }}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">{{ t('restocking.lines') }}</div>
          <div class="stat-value">{{ recommendation.items.length }}</div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.recommended') }}</h3>
          <button
            class="place-order"
            :disabled="!recommendation.items.length || placing || refreshing || !!refreshError"
            @click="placeOrder"
          >
            {{ placing ? t('restocking.placing') : t('restocking.placeOrder') }}
          </button>
        </div>

        <p v-if="message" :class="['order-message', messageKind]">{{ message }}</p>
        <p v-if="refreshError" class="order-message failure">{{ refreshError }}</p>

        <p v-if="maxUsefulBudget === 0" class="empty">{{ t('restocking.noneNeeded') }}</p>
        <p v-else-if="!recommendation.items.length" class="empty">{{ t('restocking.noneFit') }}</p>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th>{{ t('restocking.table.item') }}</th>
                <th>{{ t('restocking.table.warehouse') }}</th>
                <th class="num">{{ t('restocking.table.onHand') }}</th>
                <th class="num">{{ t('restocking.table.reorderPoint') }}</th>
                <th class="num">{{ t('restocking.table.quantity') }}</th>
                <th class="num">{{ t('restocking.table.unitCost') }}</th>
                <th class="num">{{ t('restocking.table.lineCost') }}</th>
                <th>{{ t('restocking.table.trend') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in recommendation.items" :key="`${item.sku}-${item.warehouse}`">
                <td><strong>{{ translateProductName(item.name) }}</strong><div class="sku">{{ item.sku }}</div></td>
                <td>{{ translateWarehouse(item.warehouse) }}</td>
                <td class="num">{{ item.quantity_on_hand }}</td>
                <td class="num">{{ item.reorder_point }}</td>
                <td class="num">
                  {{ item.recommended_quantity }}
                  <span v-if="isPartial(item)" class="badge warning">{{ t('restocking.partial') }}</span>
                </td>
                <td class="num">{{ money(item.unit_cost, 2) }}</td>
                <td class="num"><strong>{{ money(item.line_cost) }}</strong></td>
                <td>
                  <span v-if="item.demand_trend" :class="['badge', item.demand_trend]">{{ t(`trends.${item.demand_trend}`) }}</span>
                  <span v-else class="muted">—</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, watch, onMounted } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { useFilters } from '../composables/useFilters'
import { formatCurrencyWithDecimals } from '../utils/currency'

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency, currentLocale, translateProductName, translateWarehouse } = useI18n()
    // Restocking honors the warehouse and category filters, like the Inventory page.
    const { selectedLocation, selectedCategory, getCurrentFilters } = useFilters()

    const loading = ref(true)
    const refreshing = ref(false)
    const placing = ref(false)
    const error = ref(null)          // initial load failed: the page cannot work
    const refreshError = ref('')     // a later refresh failed: keep the slider, show it inline
    const message = ref('')
    const messageKind = ref('success')
    const budget = ref(0)
    const maxUsefulBudget = ref(0)
    const recommendation = ref({ items: [], total_cost: 0, remaining_budget: 0 })

    // Slider tops out a little above what a full refill costs, rounded to a clean step.
    const sliderStep = 500
    const sliderMax = computed(() => Math.ceil(maxUsefulBudget.value / sliderStep) * sliderStep)

    const money = (usd, decimals = 2) => formatCurrencyWithDecimals(usd || 0, currentCurrency.value, decimals)

    // A line is partial when the budget ran out before its full refill quantity (computed by the server).
    const isPartial = (item) => item.recommended_quantity < item.full_quantity

    // Requests can return out of order while the slider moves; only the latest one may update the table.
    let requestSeq = 0
    const loadRecommendations = async () => {
      const seq = ++requestSeq
      refreshing.value = true
      try {
        const data = await api.getRestockRecommendations(budget.value, getCurrentFilters())
        if (seq === requestSeq) {
          recommendation.value = data
          maxUsefulBudget.value = data.max_useful_budget
          refreshError.value = ''
          // A narrower filter can shrink the slider below the current budget; pull the budget back in.
          if (budget.value > sliderMax.value) budget.value = sliderMax.value
        }
      } catch (err) {
        if (seq === requestSeq) refreshError.value = t('restocking.loadFailed', { message: err.message })
      } finally {
        if (seq === requestSeq) refreshing.value = false
      }
    }

    let debounce = null
    watch([budget, selectedLocation, selectedCategory], () => {
      message.value = ''
      // Lock Place Order at once: until the debounced refresh lands, the table is for the old inputs.
      // Bumping the sequence also discards any request already in flight, so a response for the
      // previous budget cannot land during the debounce and re-enable Place Order (found in review, PR #1).
      requestSeq++
      refreshing.value = true
      clearTimeout(debounce)
      debounce = setTimeout(loadRecommendations, 200)
    })

    const placeOrder = async () => {
      placing.value = true
      message.value = ''
      try {
        // Send the budget the table was computed for, which matches the lines being ordered.
        const order = await api.placeRestockOrder({
          budget: recommendation.value.budget,
          items: recommendation.value.items.map(i => ({ sku: i.sku, warehouse: i.warehouse, quantity: i.recommended_quantity }))
        })
        const locale = currentLocale.value === 'ja' ? 'ja-JP' : 'en-US'
        const date = new Date(order.expected_delivery).toLocaleDateString(locale, { year: 'numeric', month: 'short', day: 'numeric' })
        messageKind.value = 'success'
        message.value = t('restocking.placed', { number: order.order_number, date })
        // Ordered units now count as on order, so refresh the picks for what is still missing.
        await loadRecommendations()
      } catch (err) {
        messageKind.value = 'failure'
        message.value = t('restocking.placeFailed', { message: err.response?.data?.detail || err.message })
      } finally {
        placing.value = false
      }
    }

    onMounted(async () => {
      try {
        // A zero-budget call returns the cost of a full refill, which sizes the slider.
        const full = await api.getRestockRecommendations(0, getCurrentFilters())
        maxUsefulBudget.value = full.max_useful_budget
        budget.value = Math.round(sliderMax.value / 2 / sliderStep) * sliderStep
        await loadRecommendations()
      } catch (err) {
        error.value = t('restocking.loadFailed', { message: err.message })
      } finally {
        loading.value = false
      }
    })

    return {
      t, translateProductName, translateWarehouse, loading, refreshing, placing, error, refreshError, message, messageKind,
      budget, maxUsefulBudget, recommendation, sliderMax, sliderStep,
      money, isPartial, placeOrder
    }
  }
}
</script>

<style scoped>
.budget-card {
  padding: 1.25rem 1.5rem;
  margin-bottom: 1.5rem;
}
.budget-row {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 0.75rem;
}
.budget-label {
  font-weight: 600;
  color: #0f172a;
}
.budget-value {
  font-size: 1.5rem;
  font-weight: 700;
  color: #0f172a;
}
.budget-slider {
  width: 100%;
  accent-color: #2563eb;
}
.budget-hint {
  margin: 0.5rem 0 0;
  color: #64748b;
  font-size: 0.875rem;
}
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.place-order {
  background: #0f172a;
  color: #fff;
  border: none;
  border-radius: 6px;
  padding: 0.6rem 1.2rem;
  font-weight: 600;
  cursor: pointer;
}
.place-order:disabled {
  background: #94a3b8;
  cursor: not-allowed;
}
.order-message {
  margin: 0 1.5rem 1rem;
  padding: 0.6rem 0.9rem;
  border-radius: 6px;
  font-size: 0.9rem;
}
.order-message.success {
  background: #dcfce7;
  color: #166534;
}
.order-message.failure {
  background: #fee2e2;
  color: #991b1b;
}
.empty {
  padding: 1rem 1.5rem;
  color: #64748b;
}
.num {
  text-align: right;
}
.sku {
  color: #64748b;
  font-size: 0.8rem;
}
.muted {
  color: #94a3b8;
}
.badge.warning {
  margin-left: 0.4rem;
}
</style>
