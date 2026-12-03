<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.budget') }}: {{ money(budget) }}</h3>
        </div>
        <input
          class="budget-slider"
          type="range"
          min="0"
          :max="sliderMax"
          step="100"
          :value="budget"
          :aria-label="t('restocking.budgetSlider')"
          @input="onBudgetInput"
        />
        <div class="slider-scale">
          <span>{{ money(0) }}</span>
          <span>{{ money(sliderMax) }}</span>
        </div>
      </div>

      <div class="stats-grid">
        <div class="stat-card info">
          <div class="stat-label">{{ t('restocking.budget') }}</div>
          <div class="stat-value">{{ money(budget) }}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">{{ t('restocking.totalCost') }}</div>
          <div class="stat-value">{{ money(totalCost) }}</div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">{{ t('restocking.remainingBudget') }}</div>
          <div class="stat-value">{{ money(remainingBudget) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('restocking.itemsToOrder') }}</div>
          <div class="stat-value">{{ lines.length }}</div>
        </div>
      </div>

      <div v-if="orderConfirmation" class="card confirmation" role="status">
        <h3 class="card-title">{{ t('restocking.confirmation.title') }}</h3>
        <p>{{ t('restocking.confirmation.orderNumber') }}: <strong>{{ orderConfirmation.order_number }}</strong></p>
        <p>{{ t('restocking.confirmation.expectedDelivery') }}: <strong>{{ formatDate(orderConfirmation.expected_delivery) }}</strong></p>
        <router-link to="/orders" class="confirmation-link">{{ t('restocking.confirmation.viewOrders') }}</router-link>
      </div>
      <div v-if="orderError" class="error">{{ orderError }}</div>
      <div v-if="fetchError" class="error" role="alert">{{ fetchError }}</div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.recommendations') }} ({{ lines.length }})</h3>
          <button
            type="button"
            class="place-order-btn"
            :disabled="lines.length === 0 || submitting || fetching"
            @click="placeOrder"
          >
            {{ submitting ? t('restocking.placing') : t('restocking.placeOrder') }}
          </button>
        </div>

        <div v-if="lines.length === 0" class="empty-state">{{ t('restocking.empty') }}</div>
        <div v-else class="table-container" :class="{ stale: fetching }">
          <table>
            <thead>
              <tr>
                <th>{{ t('restocking.table.sku') }}</th>
                <th>{{ t('restocking.table.name') }}</th>
                <th>{{ t('restocking.table.trend') }}</th>
                <th class="num">{{ t('restocking.table.quantity') }}</th>
                <th class="num">{{ t('restocking.table.unitCost') }}</th>
                <th class="num">{{ t('restocking.table.lineTotal') }}</th>
                <th class="num">{{ t('restocking.table.leadTime') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="line in lines" :key="line.sku">
                <td><strong>{{ line.sku }}</strong></td>
                <td>
                  {{ translateProductName(line.name) }}
                  <span v-if="line.partial" class="badge warning partial-badge" :title="t('restocking.partialHint')">
                    {{ t('restocking.partial') }}
                  </span>
                </td>
                <td>
                  <span :class="['badge', line.trend]">{{ t(`trends.${line.trend}`) }}</span>
                </td>
                <td class="num">{{ line.quantity }}</td>
                <td class="num">{{ money(line.unit_cost, 2) }}</td>
                <td class="num"><strong>{{ money(line.line_total, 2) }}</strong></td>
                <td class="num">{{ t('restocking.days', { count: line.lead_time_days }) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { formatCurrency, formatCurrencyWithDecimals } from '../utils/currency'

const STEP = 100
const DEBOUNCE_MS = 300

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency, currentLocale, translateProductName } = useI18n()

    const loading = ref(true)
    const error = ref(null)
    const fetchError = ref(null)
    const fetching = ref(false)
    const submitting = ref(false)
    const orderError = ref(null)
    const orderConfirmation = ref(null)

    const maxBudget = ref(0)
    const budget = ref(0)
    const lines = ref([])
    const totalCost = ref(0)
    const remainingBudget = ref(0)

    let debounceTimer = null
    // Monotonic id so a slow, outdated response can never overwrite a newer one
    let requestSeq = 0

    // Slider works in USD (API currency); display is converted by formatCurrency.
    // Round max UP to a whole step: with step=100 the browser can only reach
    // multiples of 100, so a non-multiple max would make full restock unreachable.
    const sliderMax = computed(() => Math.ceil(maxBudget.value / STEP) * STEP)

    const money = (amount, decimals = 0) => {
      return decimals > 0
        ? formatCurrencyWithDecimals(amount, currentCurrency.value, decimals)
        : formatCurrency(amount, currentCurrency.value)
    }

    const formatDate = (value) => {
      const date = new Date(value)
      if (isNaN(date.getTime())) return '-'
      return date.toLocaleDateString(currentLocale.value === 'ja' ? 'ja-JP' : 'en-US', {
        year: 'numeric',
        month: 'short',
        day: 'numeric'
      })
    }

    const applyRecommendations = (data) => {
      lines.value = data.lines
      totalCost.value = data.total_cost
      remainingBudget.value = data.remaining_budget
    }

    const fetchRecommendations = async () => {
      const seq = ++requestSeq
      fetching.value = true
      try {
        const data = await api.getRestockRecommendations(budget.value)
        if (seq !== requestSeq) return
        applyRecommendations(data)
        fetchError.value = null
      } catch (err) {
        if (seq !== requestSeq) return
        // Shown inline (not via `error`) so the slider stays usable to retry
        fetchError.value = t('restocking.loadError') + ': ' + err.message
      } finally {
        if (seq === requestSeq) fetching.value = false
      }
    }

    const onBudgetInput = (event) => {
      budget.value = Number(event.target.value)
      // A confirmation/error refers to the previous budget; clear on change
      orderConfirmation.value = null
      orderError.value = null
      // Mark stale immediately (not when the debounce fires) so Place Order stays
      // disabled until the table reflects the new budget.
      fetching.value = true
      clearTimeout(debounceTimer)
      debounceTimer = setTimeout(fetchRecommendations, DEBOUNCE_MS)
    }

    const loadInitial = async () => {
      try {
        loading.value = true
        // Budget 0 is only used to learn max_budget (cost of restocking everything)
        const probe = await api.getRestockRecommendations(0)
        maxBudget.value = probe.max_budget
        // Default to ~50% of max, rounded to the slider step
        budget.value = Math.min(
          Math.round(sliderMax.value / 2 / STEP) * STEP,
          Math.floor(sliderMax.value / STEP) * STEP
        )
        await fetchRecommendations()
      } catch (err) {
        error.value = t('restocking.loadError') + ': ' + err.message
      } finally {
        loading.value = false
      }
    }

    const placeOrder = async () => {
      // fetching is true from the first slider move until fresh lines arrive,
      // so an order can only be placed for the recommendation on screen.
      if (lines.value.length === 0 || submitting.value || fetching.value) return
      submitting.value = true
      orderError.value = null
      orderConfirmation.value = null
      try {
        orderConfirmation.value = await api.createRestockOrder(budget.value)
      } catch (err) {
        orderError.value = err.response?.data?.detail || t('restocking.orderError')
      } finally {
        submitting.value = false
      }
    }

    onMounted(loadInitial)
    onBeforeUnmount(() => clearTimeout(debounceTimer))

    return {
      t,
      loading,
      error,
      fetchError,
      fetching,
      submitting,
      orderError,
      orderConfirmation,
      budget,
      sliderMax,
      lines,
      totalCost,
      remainingBudget,
      money,
      formatDate,
      onBudgetInput,
      placeOrder,
      translateProductName
    }
  }
}
</script>

<style scoped>
.budget-slider {
  width: 100%;
  accent-color: #0f172a;
}

.slider-scale {
  display: flex;
  justify-content: space-between;
  font-size: 0.813rem;
  color: #64748b;
  margin-top: 0.25rem;
}

.place-order-btn {
  background: #0f172a;
  color: white;
  border: none;
  border-radius: 8px;
  padding: 0.5rem 1.25rem;
  font-weight: 600;
  cursor: pointer;
}

.place-order-btn:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}

.num {
  text-align: right;
}

.partial-badge {
  margin-left: 0.5rem;
}

.empty-state {
  padding: 2rem;
  text-align: center;
  color: #64748b;
}

.stale {
  opacity: 0.6;
  transition: opacity 0.2s;
}

.confirmation {
  border-color: #22c55e;
}

.confirmation p {
  color: #334155;
  margin-bottom: 0.375rem;
}

.confirmation-link {
  color: #2563eb;
  font-weight: 500;
}
</style>
