<template>
  <div class="backlog">
    <div class="page-header">
      <h2>{{ t('backlog.title') }}</h2>
      <p>{{ t('backlog.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="stats-grid">
        <div class="stat-card danger">
          <div class="stat-label">{{ t('backlog.highPriority') }}</div>
          <div class="stat-value">{{ countByPriority.high }}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">{{ t('backlog.mediumPriority') }}</div>
          <div class="stat-value">{{ countByPriority.medium }}</div>
        </div>
        <div class="stat-card info">
          <div class="stat-label">{{ t('backlog.lowPriority') }}</div>
          <div class="stat-value">{{ countByPriority.low }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('backlog.totalItems') }}</div>
          <div class="stat-value">{{ backlogItems.length }}</div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('backlog.items') }}</h3>
        </div>
        <!-- Backlog items carry no warehouse or category, so a filter can hide every row; say so
             instead of claiming there is no backlog. -->
        <div v-if="backlogItems.length === 0 && allBacklogItems.length > 0" class="backlog-empty filtered">
          <p>{{ t('backlog.noneMatchFilters') }}</p>
        </div>
        <div v-else-if="backlogItems.length === 0" class="backlog-empty">
          <p>{{ t('backlog.empty') }}</p>
        </div>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th>{{ t('backlog.table.orderId') }}</th>
                <th>{{ t('backlog.table.sku') }}</th>
                <th>{{ t('backlog.table.itemName') }}</th>
                <th>{{ t('backlog.table.quantityNeeded') }}</th>
                <th>{{ t('backlog.table.quantityAvailable') }}</th>
                <th>{{ t('backlog.table.shortage') }}</th>
                <th>{{ t('backlog.table.daysDelayed') }}</th>
                <th>{{ t('backlog.table.priority') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in backlogItems" :key="item.id">
                <td><strong>{{ item.order_id }}</strong></td>
                <td><strong>{{ item.item_sku }}</strong></td>
                <td>{{ translateProductName(item.item_name) }}</td>
                <td>{{ item.quantity_needed.toLocaleString() }}</td>
                <td>{{ item.quantity_available.toLocaleString() }}</td>
                <td>
                  <span class="badge danger">
                    {{ t('backlog.unitsShort', { count: (item.quantity_needed - item.quantity_available).toLocaleString() }) }}
                  </span>
                </td>
                <td>
                  <!-- More than a week late is shown as critical. -->
                  <span :class="item.days_delayed > 7 ? 'delay-critical' : 'delay-warning'">
                    {{ t('backlog.days', { count: item.days_delayed }) }}
                  </span>
                </td>
                <td>
                  <span :class="['badge', item.priority]">{{ t(`priority.${item.priority}`) }}</span>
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
import { ref, onMounted, watch, computed } from 'vue'
import { api } from '../api'
import { useFilters } from '../composables/useFilters'
import { useI18n } from '../composables/useI18n'

export default {
  name: 'Backlog',
  setup() {
    const { t, translateProductName } = useI18n()
    const loading = ref(true)
    const error = ref(null)
    const allBacklogItems = ref([])
    const inventoryItems = ref([])

    // Use shared filters. Backlog items have no warehouse or category of their own,
    // so they are matched to the filters through the SKUs of the filtered inventory.
    const { selectedLocation, selectedCategory, getCurrentFilters } = useFilters()

    const backlogItems = computed(() => {
      if (selectedLocation.value === 'all' && selectedCategory.value === 'all') {
        return allBacklogItems.value
      }
      const validSkus = new Set(inventoryItems.value.map(item => item.sku))
      return allBacklogItems.value.filter(b => validSkus.has(b.item_sku))
    })

    const countByPriority = computed(() => {
      const counts = { high: 0, medium: 0, low: 0 }
      for (const item of backlogItems.value) {
        if (item.priority in counts) counts[item.priority]++
      }
      return counts
    })

    const loadBacklog = async () => {
      try {
        loading.value = true
        error.value = null
        const filters = getCurrentFilters()
        const [backlogData, inventoryData] = await Promise.all([
          api.getBacklog(),
          api.getInventory({ warehouse: filters.warehouse, category: filters.category })
        ])
        allBacklogItems.value = backlogData
        inventoryItems.value = inventoryData
      } catch (err) {
        error.value = t('backlog.loadFailed') + ': ' + err.message
      } finally {
        loading.value = false
      }
    }

    // Watch for filter changes and reload data
    watch([selectedLocation, selectedCategory], loadBacklog)
    onMounted(loadBacklog)

    return {
      t,
      translateProductName,
      loading,
      error,
      allBacklogItems,
      backlogItems,
      countByPriority
    }
  }
}
</script>

<style scoped>
.backlog-empty {
  padding: 3rem;
  text-align: center;
}

.backlog-empty p {
  font-size: 1.125rem;
  color: #10b981;
  font-weight: 600;
}

.backlog-empty.filtered p {
  color: #64748b;
}

.delay-critical {
  color: #ef4444;
}

.delay-warning {
  color: #f59e0b;
}
</style>
