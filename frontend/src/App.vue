<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref } from 'vue'
import { Activity, Bot, Layers3, Map, PanelLeftOpen, Plus, X } from 'lucide-vue-next'
import FloatingPanel from './components/FloatingPanel.vue'
import PlannerPanel from './components/PlannerPanel.vue'

const MapCanvas = defineAsyncComponent(() => import('./components/MapCanvas.vue'))
const AgentPanel = defineAsyncComponent(() => import('./components/AgentPanel.vue'))
import {
  getAgentSession,
  getAgentSessions,
  getHealth,
  optimizeRoute,
  planShadeRoute,
  planRoute,
  searchPois,
  streamAgentChat,
} from './services/api'
import type {
  AgentTrace,
  AlgorithmName,
  ChatMessage,
  ConversationSummary,
  Coordinate,
  GeocodeResult,
  HealthStatus,
  NetworkType,
  OptimizeResult,
  PoiFeature,
  PoiSearchResult,
  RouteContext,
  RouteResult,
  ShadePlanResult,
  WeightKind,
} from './types'

const WEST_LAKE = { latitude: 30.2525, longitude: 120.1552 }
const health = ref<HealthStatus | null>(null)
const route = ref<RouteResult | null>(null)
const baselineRoute = ref<RouteResult | null>(null)
const shadeResult = ref<ShadePlanResult | null>(null)
const routeStopInfo = ref<GeocodeResult[]>([])
const priorRoutes = ref<RouteResult[]>([])
const pois = ref<PoiFeature[]>([])
const poiLoaded = ref(false)
const dataSource = ref('')
const planning = ref(false)
const optimizing = ref(false)
const optimizeResult = ref<OptimizeResult | null>(null)
const selectedAlgorithm = ref<AlgorithmName | ''>('')
const agentThinking = ref(false)
const agentSteps = ref<AgentTrace[]>([])
const plannerOpen = ref(true)
// 窄屏下两个面板无法并排；默认先展示路线规划器，Agent 从底部按钮打开。
const agentOpen = ref(window.innerWidth >= 900)
const agentSessions = ref<ConversationSummary[]>([])
const plannerPanel = ref<InstanceType<typeof PlannerPanel> | null>(null)
const selectedPoi = ref<PoiFeature | null>(null)
const toast = ref('')
const dataWarningShown = ref(false)
const storedSessionId = window.localStorage.getItem('zyourroad.session-id')
const sessionId = ref(storedSessionId || `session-${crypto.randomUUID()}`)
window.localStorage.setItem('zyourroad.session-id', sessionId.value)
const welcomeMessage: ChatMessage = {
  id: 'welcome',
  role: 'agent',
  content:
    '你好，我是 YourRoad。告诉我你想去哪里、偏好什么、最多走多远，我会调用真实OSM工具完成规划与验证。',
}
const messages = ref<ChatMessage[]>([
  {
    ...welcomeMessage,
  },
])
let healthTimer: number | undefined

const mapContext = computed(() => {
  const point = route.value?.visited_points[0] ?? pois.value[0]
  if (!point) return '城市旅游路径规划'
  const { latitude, longitude } = point
  if (
    latitude >= 30.6 && latitude <= 31.9
    && longitude >= 120.84 && longitude <= 122.2
  ) return '上海 · 离线城市包'
  if (
    latitude >= 39.4 && latitude <= 41.1
    && longitude >= 115.4 && longitude <= 117.6
  ) return '北京 · 离线城市包'
  if (
    latitude >= 29.8 && latitude <= 30.6
    && longitude >= 119.8 && longitude <= 120.6
  ) return '杭州 · 西湖实验区'
  if (
    latitude >= 27 && latitude <= 31.3
    && longitude >= 118 && longitude <= 123
  ) return '浙江 · 离线城市包'
  return '自定义城市区域'
})

const demoOnly = computed(() => {
  const demoReady = Boolean(health.value?.demo_cache?.ready)
  const offlineReady = (health.value?.offline_regions ?? []).some(
    (region) => region.available,
  )
  return demoReady && !offlineReady
})

function poiSourceLabel(source: PoiSearchResult['source'], agent = false) {
  const prefix = agent ? 'Agent · ' : ''
  if (source === 'demo-cache') return `${prefix}西湖演示缓存`
  if (source === 'offline-region') return `${prefix}离线城市数据包`
  if (source === 'query-cache') return `${prefix}OSM查询缓存`
  return `${prefix}OSM实时查询`
}

function showToast(message: string) {
  toast.value = message
  window.setTimeout(() => {
    if (toast.value === message) toast.value = ''
  }, 3600)
}

function clearShadeComparison() {
  baselineRoute.value = null
  shadeResult.value = null
}

function handleShadeToggle() {
  clearShadeComparison()
}

async function searchPoisSafely(
  center: { latitude: number; longitude: number },
  categories: string[],
) {
  try {
    return await searchPois(center, categories, 3000)
  } catch {
    // 周边 POI 只是地图增强；失败时仍要展示已算出的路线。
    showToast('周边POI暂不可用，路线结果已保留')
    return null
  }
}

function applyPoiResult(result: PoiSearchResult | null) {
  if (!result) return
  pois.value = result.pois
  poiLoaded.value = true
  dataSource.value = poiSourceLabel(result.source)
}

let poiRequestToken = 0

function resetPoiState() {
  pois.value = []
  poiLoaded.value = false
  dataSource.value = ''
}

function loadPoisInBackground(
  center: { latitude: number; longitude: number },
  categories: string[],
) {
  const token = ++poiRequestToken
  void searchPoisSafely(center, categories).then((result) => {
    // 慢查询可能在用户已经重新规划后才返回，只接受最新一次结果。
    if (token === poiRequestToken) applyPoiResult(result)
  })
}

async function loadHealth() {
  try {
    health.value = await getHealth()
  } catch {
    health.value = null
  }
  const visibleWarnings = (health.value?.data_warnings ?? []).filter(
    (warning) => !warning.includes('离线包未就绪'),
  )
  if (visibleWarnings.length) {
    if (!dataWarningShown.value) {
      showToast(visibleWarnings[0]!)
      dataWarningShown.value = true
    }
  } else if (health.value?.data_ready) {
    dataWarningShown.value = false
  }
}

async function loadDemoPois() {
  try {
    const result = await searchPois(WEST_LAKE, ['attraction', 'history', 'park'], 3000)
    pois.value = result.pois
    poiLoaded.value = true
    dataSource.value = poiSourceLabel(result.source)
  } catch (error) {
    showToast(error instanceof Error ? error.message : 'POI加载失败')
  }
}

async function handlePlan(payload: {
  points: GeocodeResult[]
  categories: string[]
  weight: WeightKind
  closedLoop: boolean
  networkType: NetworkType
  stayMinutesPerStop: number
  stayMinutes: number[]
  maxDurationMin: number | null
  shadeEnabled: boolean
  shadeLocalDatetime: string | null
  maxDetourPercent: number
}) {
  if (payload.points.length < 2) return
  planning.value = true
  resetPoiState()
  priorRoutes.value = []
  optimizeResult.value = null
  selectedAlgorithm.value = ''
  selectedPoi.value = null
  clearShadeComparison()
  try {
    const start = payload.points[0]!
    const end = payload.points[payload.points.length - 1]!
    const waypoints = payload.points.slice(1, -1)
    const center = {
      latitude:
        payload.points.reduce((sum, point) => sum + point.latitude, 0)
        / payload.points.length,
      longitude:
        payload.points.reduce((sum, point) => sum + point.longitude, 0)
        / payload.points.length,
    }
    loadPoisInBackground(center, payload.categories)
    const routeOptions = {
      closedLoop: payload.closedLoop,
      weight: payload.weight,
      networkType: payload.networkType,
      stayMinutes: payload.stayMinutes.slice(1),
      stayMinutesPerStop: payload.stayMinutesPerStop,
      maxDurationMin: payload.maxDurationMin,
    }
    if (payload.shadeEnabled && payload.shadeLocalDatetime) {
      try {
        const result = await planShadeRoute(start, end, waypoints, {
          ...routeOptions,
          localDatetime: payload.shadeLocalDatetime,
          maxDetourPercent: payload.maxDetourPercent,
        })
        shadeResult.value = result
        baselineRoute.value = result.baseline_route
        route.value = result.shaded_route
        dataSource.value = `${dataSource.value || 'OSM'} · 日照 ${result.solar.local_datetime.slice(11, 16)}`
      } catch (shadeError) {
        clearShadeComparison()
        route.value = await planRoute(start, end, waypoints, routeOptions)
        showToast(
          `阴凉计算失败，已保留原路线：${
            shadeError instanceof Error ? shadeError.message : '未知错误'
          }`,
        )
      }
    } else {
      route.value = await planRoute(start, end, waypoints, routeOptions)
    }
    routeStopInfo.value = payload.closedLoop && payload.points.length > 1
      ? payload.points.slice(0, -1)
      : [...payload.points]
  } catch (error) {
    showToast(error instanceof Error ? error.message : '路线规划失败')
  } finally {
    planning.value = false
  }
}

async function handleOptimize(payload: {
  start: GeocodeResult
  attractions: GeocodeResult[]
  networkType: NetworkType
  categories: string[]
  stayMinutes: number[]
  stayMinutesPerStop: number
  maxDurationMin: number | null
  weight: WeightKind
  closedLoop: boolean
  shadeEnabled: boolean
  shadeLocalDatetime: string | null
  maxDetourPercent: number
}) {
  if (payload.attractions.length < 2) return
  resetPoiState()
  optimizing.value = true
  selectedPoi.value = null
  clearShadeComparison()
  try {
    const points = [payload.start, ...payload.attractions]
    const center = {
      latitude: points.reduce((sum, point) => sum + point.latitude, 0) / points.length,
      longitude: points.reduce((sum, point) => sum + point.longitude, 0) / points.length,
    }
    loadPoisInBackground(center, payload.categories)
    const result = await optimizeRoute(
      payload.start,
      payload.attractions,
      payload.start.display_name.split(',')[0] ?? '起点',
      payload.attractions.map((point) => point.display_name.split(',')[0] ?? '景点'),
      {
        stayMinutes: payload.stayMinutes,
        weight: payload.weight,
        stayMinutesPerStop: payload.stayMinutesPerStop,
        maxDurationMin: payload.maxDurationMin,
        closedLoop: payload.closedLoop,
        networkType: payload.networkType,
      },
    )
    optimizeResult.value = result
    priorRoutes.value = []
    const preferred = result.algorithms.find(
      (item) => item.algorithm === result.preferred_algorithm,
    ) ?? result.algorithms[0]
    selectedAlgorithm.value = preferred?.algorithm ?? ''
    if (preferred) {
      routeStopInfo.value = buildOptimizedStops(
        payload.start,
        payload.attractions,
        preferred,
      )
      route.value = preferred.route
      if (payload.shadeEnabled && payload.shadeLocalDatetime) {
        try {
          const orderedPoints = preferred.route.visited_points
          const orderedStart = orderedPoints[0] ?? payload.start
          const orderedAttractions = orderedPoints.slice(1)
          const orderedEnd = payload.closedLoop
            ? orderedStart
            : orderedAttractions[orderedAttractions.length - 1] ?? orderedStart
          const orderedWaypoints = payload.closedLoop
            ? orderedAttractions
            : orderedAttractions.slice(0, -1)
          const shade = await planShadeRoute(
            orderedStart,
            orderedEnd,
            orderedWaypoints,
            {
              weight: payload.weight,
              closedLoop: payload.closedLoop,
              networkType: payload.networkType,
              stayMinutes: preferred.route.stay_minutes_by_stop ?? [],
              stayMinutesPerStop: payload.stayMinutesPerStop,
              maxDurationMin: payload.maxDurationMin,
              localDatetime: payload.shadeLocalDatetime,
              maxDetourPercent: payload.maxDetourPercent,
            },
          )
          shadeResult.value = shade
          baselineRoute.value = shade.baseline_route
          route.value = shade.shaded_route
        } catch (shadeError) {
          clearShadeComparison()
          showToast(
            `阴凉计算失败，已保留优化后的原路线：${
              shadeError instanceof Error ? shadeError.message : '未知错误'
            }`,
          )
        }
      }
    }
  } catch (error) {
    showToast(error instanceof Error ? error.message : '顺序优化失败')
  } finally {
    optimizing.value = false
  }
}

async function handleReplan(payload: {
  points: GeocodeResult[]
  stayMinutesPerStop: number
  stayMinutes: number[]
  maxDurationMin: number | null
  categories: string[]
  weight: WeightKind
  closedLoop: boolean
  networkType: NetworkType
  shadeEnabled: boolean
  shadeLocalDatetime: string | null
  maxDetourPercent: number
}) {
  if (payload.points.length < 2) return
  resetPoiState()
  const previous = route.value
  planning.value = true
  selectedPoi.value = null
  clearShadeComparison()
  try {
    const first = payload.points[0]!
    const last = payload.points[payload.points.length - 1]!
    const start = first
    const end = payload.closedLoop ? first : last
    const waypoints = payload.closedLoop
      ? payload.points.slice(1)
      : payload.points.slice(1, -1)
    const stayMinutes = payload.stayMinutes.slice(1)
    if (payload.closedLoop && !samePoint(first, last)) {
      // 闭环请求会在终点重复起点，为这个“返回起点”补一个 0 停留。
      stayMinutes.push(0)
    }
    const center = {
      latitude:
        payload.points.reduce((sum, point) => sum + point.latitude, 0)
        / payload.points.length,
      longitude:
        payload.points.reduce((sum, point) => sum + point.longitude, 0)
        / payload.points.length,
    }
    loadPoisInBackground(center, payload.categories)
    const routeOptions = {
      weight: payload.weight,
      closedLoop: payload.closedLoop,
      networkType: payload.networkType,
      stayMinutesPerStop: payload.stayMinutesPerStop,
      stayMinutes,
      maxDurationMin: payload.maxDurationMin,
    }
    if (payload.shadeEnabled && payload.shadeLocalDatetime) {
      try {
        const shade = await planShadeRoute(start, end, waypoints, {
          ...routeOptions,
          localDatetime: payload.shadeLocalDatetime,
          maxDetourPercent: payload.maxDetourPercent,
        })
        shadeResult.value = shade
        baselineRoute.value = shade.baseline_route
        route.value = shade.shaded_route
      } catch (shadeError) {
        clearShadeComparison()
        route.value = await planRoute(start, end, waypoints, routeOptions)
        showToast(
          `阴凉计算失败，已保留原路线：${
            shadeError instanceof Error ? shadeError.message : '未知错误'
          }`,
        )
      }
    } else {
      route.value = await planRoute(start, end, waypoints, routeOptions)
    }
    optimizeResult.value = null
    selectedAlgorithm.value = ''
    if (previous) {
      priorRoutes.value = [...priorRoutes.value, previous].slice(-5)
    }
    routeStopInfo.value = [...payload.points]
  } catch (error) {
    showToast(error instanceof Error ? error.message : '仅保留地点规划失败')
  } finally {
    planning.value = false
  }
}

function handleSelectAlgorithm(algorithm: AlgorithmName) {
  const selected = optimizeResult.value?.algorithms.find((item) => item.algorithm === algorithm)
  if (!selected) return
  priorRoutes.value = []
  clearShadeComparison()
  selectedAlgorithm.value = algorithm
  routeStopInfo.value = orderedRouteStopInfo(
    selected.route.visited_points,
    selected.names,
    routeStopInfo.value,
  )
  route.value = selected.route
}

function addSelectedPoiToRoute() {
  if (!selectedPoi.value) return
  plannerPanel.value?.addPoi(selectedPoi.value)
  showToast(`已将“${selectedPoi.value.name}”加入路线`)
  selectedPoi.value = null
}

async function refreshAgentSessions() {
  try {
    agentSessions.value = await getAgentSessions()
  } catch {
    // Chat remains usable when the optional history list is unavailable.
  }
}

function createNewConversation() {
  if (agentThinking.value) return
  sessionId.value = `session-${crypto.randomUUID()}`
  window.localStorage.setItem('zyourroad.session-id', sessionId.value)
  messages.value = [{ ...welcomeMessage, id: `welcome-${crypto.randomUUID()}` }]
  agentSteps.value = []
  route.value = null
  clearShadeComparison()
  routeStopInfo.value = []
  priorRoutes.value = []
  optimizeResult.value = null
  selectedAlgorithm.value = ''
  dataSource.value = '新对话'
}

async function selectConversation(selectedSessionId: string, force = false) {
  if (
    agentThinking.value
    || (!force && selectedSessionId === sessionId.value)
  ) return
  try {
    const history = await getAgentSession(selectedSessionId)
    sessionId.value = selectedSessionId
    window.localStorage.setItem('zyourroad.session-id', selectedSessionId)
    messages.value = history.messages.map((message) => ({
      id: message.id,
      role: message.role,
      content: message.content,
    }))
    if (!messages.value.length) messages.value = [{ ...welcomeMessage }]
    agentSteps.value = history.traces
    route.value = history.route ?? null
    clearShadeComparison()
    routeStopInfo.value = [...(history.route_stops ?? [])]
    priorRoutes.value = []
    optimizeResult.value = null
    selectedAlgorithm.value = ''
    selectedPoi.value = null
    if (history.poi_result) {
      pois.value = history.poi_result.pois
      poiLoaded.value = true
      dataSource.value = poiSourceLabel(history.poi_result.source, true)
    }
  } catch (error) {
    showToast(error instanceof Error ? error.message : '会话加载失败')
  }
}

function samePoint(
  first: { latitude: number; longitude: number },
  second: { latitude: number; longitude: number },
) {
  return (
    Math.abs(first.latitude - second.latitude) < 0.000001
    && Math.abs(first.longitude - second.longitude) < 0.000001
  )
}

function shortNameOf(point: GeocodeResult) {
  return point.display_name.split(',')[0] ?? point.display_name
}

function buildOptimizedStops(
  start: GeocodeResult,
  attractions: GeocodeResult[],
  preferred: OptimizeResult['algorithms'][number] | undefined,
) {
  const pool = [start, ...attractions]
  if (!preferred?.route.visited_points.length) return pool
  return orderedRouteStopInfo(
    preferred.route.visited_points,
    preferred.names,
    pool,
  )
}

function orderedRouteStopInfo(
  points: Coordinate[],
  names: string[],
  pool: GeocodeResult[],
) {
  return points.map((point, index) => {
    const name = index === 0
      ? '起点'
      : names[index - 1] ?? `地点${index + 1}`
    const matched = pool.find((item) => samePoint(item, point))
      ?? (index === 0
        ? undefined
        : pool.find((item) => shortNameOf(item) === names[index - 1]))
    if (matched) return matched
    return {
      query: name,
      display_name: name,
      latitude: point.latitude,
      longitude: point.longitude,
    }
  })
}

function buildRouteContext(): RouteContext | null {
  const current = route.value
  if (!current) return null
  const stays = current.stay_minutes_by_stop ?? []
  const plannerNames = plannerPanel.value?.routeNames?.() ?? []
  const stops = current.visited_points.map((point, index) => {
    const poi = pois.value.find((item) => samePoint(item, point))
    return {
      index: index + 1,
      name: plannerNames[index] ?? poi?.name ?? `地点${index + 1}`,
      latitude: point.latitude,
      longitude: point.longitude,
      stay_minutes:
        index === 0
          ? 0
          : stays[index - 1] ?? current.stay_minutes_per_stop ?? 0,
    }
  })
  return {
    distance_m: current.distance_m,
    estimated_duration_min: current.estimated_duration_min,
    stay_minutes_per_stop: current.stay_minutes_per_stop ?? 0,
    stay_minutes_by_stop: stays,
    total_duration_min:
      current.total_duration_min ?? current.estimated_duration_min,
    max_duration_min: current.max_duration_min ?? null,
    within_budget: current.within_budget ?? null,
    network_type: current.network_type,
    weight: current.weight,
    closed_loop: current.closed_loop,
    source: optimizeResult.value ? 'optimize' : 'planner',
    stops,
    segments: current.segments.map((segment) => ({
      index: segment.index,
      distance_m: segment.distance_m,
      duration_min: segment.duration_min ?? 0,
    })),
  }
}

async function handleAgentMessage(message: string) {
  messages.value.push({
    id: crypto.randomUUID(),
    role: 'user',
    content: message,
  })
  agentSteps.value = []
  agentThinking.value = true
  try {
    await streamAgentChat(message, sessionId.value, {
      onStatus: (status) => {
        dataSource.value = status
      },
      onTrace: (trace) => {
        const index = agentSteps.value.findIndex((step) => step.id === trace.id)
        if (index === -1) agentSteps.value.push(trace)
        else agentSteps.value[index] = trace
      },
      onMessage: (response) => {
        if (response.route) {
          route.value = response.route
          routeStopInfo.value = [...(response.route_stops ?? [])]
          priorRoutes.value = []
          optimizeResult.value = null
          selectedAlgorithm.value = ''
          dataSource.value = 'Agent · OSM真实路网'
          clearShadeComparison()
        }
        if (response.poi_result) {
          pois.value = response.poi_result.pois
          poiLoaded.value = true
          dataSource.value = poiSourceLabel(response.poi_result.source, true)
        }
        messages.value.push({
          id: crypto.randomUUID(),
          role: 'agent',
          content: response.answer || 'Agent已完成处理，但没有返回文本。',
        })
        void refreshAgentSessions()
      },
      onError: (error) => {
        messages.value.push({
          id: crypto.randomUUID(),
          role: 'system',
          content: error,
        })
        void refreshAgentSessions()
      },
    }, buildRouteContext())
  } catch (error) {
    messages.value.push({
      id: crypto.randomUUID(),
      role: 'system',
      content: error instanceof Error ? error.message : 'Agent连接失败',
    })
    void refreshAgentSessions()
  } finally {
    agentThinking.value = false
  }
}

onMounted(async () => {
  await loadHealth()
  if (!health.value) {
    showToast('后端尚未启动，请运行 start-backend.ps1')
  }
  healthTimer = window.setInterval(loadHealth, 20_000)
  await loadDemoPois()
  await refreshAgentSessions()
  if (
    storedSessionId
    && agentSessions.value.some((session) => session.session_id === storedSessionId)
  ) {
    await selectConversation(storedSessionId, true)
  }
})

onUnmounted(() => {
  if (healthTimer !== undefined) window.clearInterval(healthTimer)
})
</script>

<template>
  <main class="app-shell">
    <MapCanvas
      :route="route"
      :baseline-route="baselineRoute"
      :shade-areas="shadeResult?.shade_areas ?? null"
      :prior-routes="priorRoutes"
      :pois="pois"
      @select-poi="selectedPoi = $event"
    />
    <div class="map-vignette" />
    <div class="ambient ambient--one" />
    <div class="ambient ambient--two" />

    <header class="topbar glass-panel">
      <div class="brand-mark">
        <Map :size="21" />
      </div>
      <div class="brand">
        <strong>ZYourRoad</strong>
        <span>PATH INTELLIGENCE</span>
      </div>
      <div class="topbar-divider" />
      <div class="topbar-context">
        <Layers3 :size="14" />
        {{ mapContext }}
      </div>
      <div class="system-status">
        <span :class="{ online: health?.status === 'ok' }" />
        <div>
          <strong>{{ health?.status === 'ok' ? 'SYSTEM ONLINE' : 'CONNECTING' }}</strong>
          <small>{{ health?.dsh_model || 'DeepSeek Harness' }}</small>
        </div>
      </div>
    </header>

    <FloatingPanel
      v-model:open="plannerOpen"
      panel-id="planner"
      title="路线规划器"
      :initial-width="440"
      :initial-height="720"
      :initial-x="24"
      :initial-y="98"
      :min-width="380"
      :min-height="520"
    >
      <PlannerPanel
        ref="plannerPanel"
        :loading="planning"
        :optimizing="optimizing"
        :route="route"
        :pois="pois"
        :route-stop-info="routeStopInfo"
        :poi-count="poiLoaded ? pois.length : null"
        :data-source="dataSource"
        :comparison="optimizeResult"
        :selected-algorithm="selectedAlgorithm"
        :shade-result="shadeResult"
        :demo-only="demoOnly"
        @plan="handlePlan"
        @optimize="handleOptimize"
        @replan="handleReplan"
        @select-algorithm="handleSelectAlgorithm"
        @shade-toggle="handleShadeToggle"
      />
    </FloatingPanel>

    <FloatingPanel
      v-model:open="agentOpen"
      panel-id="agent"
      title="DeepSeek Harness Agent"
      :initial-width="480"
      :initial-height="720"
      :initial-right="24"
      :initial-y="98"
      :min-width="400"
      :min-height="520"
    >
      <AgentPanel
        :messages="messages"
        :steps="agentSteps"
        :sessions="agentSessions"
        :current-session-id="sessionId"
        :thinking="agentThinking"
        :configured="Boolean(health?.deepseek_configured)"
        @new-chat="createNewConversation"
        @select-session="selectConversation"
        @send="handleAgentMessage"
      />
    </FloatingPanel>

    <div v-if="!plannerOpen || !agentOpen" class="window-dock">
      <button v-if="!plannerOpen" type="button" @click="plannerOpen = true">
        <PanelLeftOpen :size="15" />
        路线规划器
      </button>
      <button v-if="!agentOpen" type="button" @click="agentOpen = true">
        <Bot :size="15" />
        Agent
      </button>
    </div>

    <div v-if="selectedPoi" class="poi-card glass-panel">
      <button class="poi-card__close" type="button" aria-label="关闭" @click="selectedPoi = null">
        <X :size="15" />
      </button>
      <span class="poi-card__kicker">SELECTED POINT</span>
      <strong>{{ selectedPoi.name }}</strong>
      <div class="poi-card__meta">
        <Activity :size="13" />
        {{ Object.keys(selectedPoi.categories).join(' · ') || 'OSM POI' }}
      </div>
      <small v-if="selectedPoi.suggested_stay_minutes" class="poi-card__stay">
        建议停留 {{ selectedPoi.suggested_stay_minutes }} 分钟
        <template v-if="selectedPoi.opening_hours">
          · {{ selectedPoi.opening_hours }}
        </template>
      </small>
      <small v-if="selectedPoi.scenic_note" class="poi-card__stay">
        {{ selectedPoi.scenic_note }}
      </small>
      <small>
        {{ selectedPoi.latitude.toFixed(5) }},
        {{ selectedPoi.longitude.toFixed(5) }}
      </small>
      <button class="poi-card__add" type="button" @click="addSelectedPoiToRoute">
        <Plus :size="13" />
        加入当前路线
      </button>
    </div>

    <Transition name="toast">
      <div v-if="toast" class="toast">{{ toast }}</div>
    </Transition>

    <div class="map-credit">© OpenStreetMap contributors</div>
  </main>
</template>
