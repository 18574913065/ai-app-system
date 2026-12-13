<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { getDashboard, type DashboardData } from "@/api/ai";

defineOptions({ name: "Welcome" });

const stats = ref<DashboardData | null>(null);
const loading = ref(false);

const equipmentBars = computed(() => {
  const s = stats.value;
  if (!s || s.equipment_total <= 0) return [];
  return [
    {
      label: "空闲",
      count: s.equipment_idle,
      color: "var(--el-color-success)"
    },
    {
      label: "使用中",
      count: s.equipment_in_use,
      color: "var(--el-color-warning)"
    },
    {
      label: "维护中",
      count: s.equipment_maintenance,
      color: "var(--el-color-danger)"
    }
  ].map(item => ({
    ...item,
    pct: Math.round((item.count / s.equipment_total) * 100)
  }));
});

const weeklyMax = computed(() => {
  const arr = stats.value?.weekly_reported || [];
  return Math.max(1, ...arr.map(d => d.quantity));
});

onMounted(async () => {
  loading.value = true;
  try {
    const result = await getDashboard();
    stats.value = result.data;
  } catch {
    // 首页统计加载失败不阻塞
  } finally {
    loading.value = false;
  }
});
</script>

<template>
  <div class="dashboard-page">
    <!-- KPI 仪表簇 -->
    <div v-loading="loading" class="kpi-strip">
      <div class="kpi-item">
        <span class="kpi-value">{{ stats?.work_order_total ?? "—" }}</span>
        <span class="kpi-label">工单总数</span>
      </div>
      <div class="kpi-divider" />
      <div class="kpi-item">
        <span class="kpi-value kpi-value--warning">
          {{ stats?.work_order_in_progress ?? "—" }}
        </span>
        <span class="kpi-label">生产中</span>
      </div>
      <div class="kpi-divider" />
      <div class="kpi-item">
        <span class="kpi-value kpi-value--success">
          {{ stats?.work_order_completed ?? "—" }}
        </span>
        <span class="kpi-label">已完工</span>
      </div>
      <div class="kpi-divider" />
      <div class="kpi-item">
        <span class="kpi-value kpi-value--primary">
          {{ stats?.total_reported_quantity ?? "—" }}
        </span>
        <span class="kpi-label">累计完工</span>
      </div>
    </div>

    <!-- 底部双栏 -->
    <div class="bottom-grid">
      <!-- 设备状态 -->
      <section class="panel">
        <h3 class="panel-title">设备状态</h3>
        <div class="equip-summary">
          <span class="equip-total">{{ stats?.equipment_total ?? 0 }}</span>
          <span class="equip-total-label">台设备</span>
        </div>
        <div class="equip-bars">
          <div
            v-for="item in equipmentBars"
            :key="item.label"
            class="equip-row"
          >
            <span class="equip-dot" :style="{ background: item.color }" />
            <span class="equip-label">{{ item.label }}</span>
            <div class="equip-track">
              <div
                class="equip-fill"
                :style="{ width: `${item.pct}%`, background: item.color }"
              />
            </div>
            <span class="equip-count">{{ item.count }}</span>
          </div>
        </div>
      </section>

      <!-- 报工趋势 -->
      <section class="panel panel--grow">
        <h3 class="panel-title">近 7 天报工趋势</h3>
        <div class="trend-chart">
          <div
            v-for="item in stats?.weekly_reported || []"
            :key="item.date"
            class="trend-col"
          >
            <span class="trend-value">
              {{ item.quantity > 0 ? item.quantity : "" }}
            </span>
            <div class="trend-track">
              <div
                class="trend-bar"
                :style="{
                  height: `${Math.max(2, (item.quantity / weeklyMax) * 100)}%`
                }"
              />
            </div>
            <span class="trend-date">{{ item.date.slice(5) }}</span>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.dashboard-page {
  display: flex;
  flex-direction: column;
  gap: 20px;
  padding: 24px;
}

/* ── KPI 仪表簇 ── */
.kpi-strip {
  display: flex;
  align-items: center;
  padding: 28px 32px;
  background: var(--el-bg-color-overlay);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.kpi-item {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  align-items: center;
}

.kpi-divider {
  width: 1px;
  height: 40px;
  background: var(--el-border-color-lighter);
}

.kpi-value {
  font-size: 36px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
  color: var(--el-text-color-primary);
}

.kpi-value--primary {
  color: var(--el-color-primary);
}

.kpi-value--warning {
  color: var(--el-color-warning);
}

.kpi-value--success {
  color: var(--el-color-success);
}

.kpi-label {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

/* ── 底部双栏 ── */
.bottom-grid {
  display: grid;
  grid-template-columns: 340px 1fr;
  gap: 20px;
}

.panel {
  padding: 20px 24px;
  background: var(--el-bg-color-overlay);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.panel--grow {
  min-width: 0;
}

.panel-title {
  margin: 0 0 16px;
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

/* ── 设备状态 ── */
.equip-summary {
  display: flex;
  gap: 6px;
  align-items: baseline;
  margin-bottom: 20px;
}

.equip-total {
  font-size: 32px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: var(--el-text-color-primary);
}

.equip-total-label {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.equip-bars {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.equip-row {
  display: flex;
  gap: 10px;
  align-items: center;
}

.equip-dot {
  flex-shrink: 0;
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.equip-label {
  flex-shrink: 0;
  width: 42px;
  font-size: 13px;
  color: var(--el-text-color-regular);
}

.equip-track {
  flex: 1;
  height: 6px;
  overflow: hidden;
  background: var(--el-fill-color-light);
  border-radius: 3px;
}

.equip-fill {
  height: 100%;
  border-radius: 3px;
  transition: width 0.4s;
}

.equip-count {
  flex-shrink: 0;
  width: 20px;
  font-size: 14px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  text-align: right;
  color: var(--el-text-color-primary);
}

/* ── 报工趋势 ── */
.trend-chart {
  display: flex;
  gap: 12px;
  align-items: flex-end;
  height: 180px;
  padding-top: 24px;
}

.trend-col {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 6px;
  align-items: center;
  height: 100%;
}

.trend-value {
  height: 18px;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  color: var(--el-text-color-secondary);
}

.trend-track {
  display: flex;
  flex: 1;
  align-items: flex-end;
  width: 100%;
  max-width: 48px;
}

.trend-bar {
  width: 100%;
  background: var(--el-color-primary);
  border-radius: 4px 4px 0 0;
  transition: height 0.4s;
}

.trend-date {
  font-size: 11px;
  color: var(--el-text-color-secondary);
}

/* ── 响应式 ── */
@media screen and (width <= 768px) {
  .kpi-strip {
    flex-wrap: wrap;
    gap: 16px;
    padding: 20px;
  }

  .kpi-divider {
    display: none;
  }

  .kpi-item {
    flex-basis: 40%;
  }

  .bottom-grid {
    grid-template-columns: 1fr;
  }
}
</style>
