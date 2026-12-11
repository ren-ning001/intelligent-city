<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  ArrowDown,
  ArrowUp,
  Compass,
  Download,
  Footprints,
  ListPlus,
  MapPinned,
  RotateCcw,
  Sparkles,
  SunMedium,
  Copy,
  X,
} from 'lucide-vue-next'
import type {
  AlgorithmName,
  Coordinate,
  GeocodeResult,
  NetworkType,
  OptimizeResult,
  PoiFeature,
  RouteResult,
  ShadePlanResult,
  WeightKind,
} from '../types'
import {
  comparisonCsv,
  downloadText,
  exportStamp,
  pairsCsv,
  routeGeoJson,
  routeGpx,
} from '../utils/export'
import LocationSearchInput from './LocationSearchInput.vue'

type PlannerMode = 'endpoints' | 'places'

interface ShadeRequestOptions {
  shadeEnabled: boolean
  shadeLocalDatetime: string | null
  maxDetourPercent: number
}

const props = defineProps<{
  loading: boolean
  optimizing?: boolean
  route: RouteResult | null
  pois?: PoiFeature[]
  routeStopInfo?: GeocodeResult[]
  poiCount: number | null
  dataSource: string
  comparison?: OptimizeResult | null
  selectedAlgorithm?: AlgorithmName | ''
  demoOnly?: boolean
  shadeResult?: ShadePlanResult | null
}>()

const emit = defineEmits<{
  plan: [payload: {
    points: GeocodeResult[]
    categories: string[]
    weight: WeightKind
    closedLoop: boolean
    networkType: NetworkType
    stayMinutesPerStop: number
    stayMinutes: number[]
    maxDurationMin: number | null
  } & ShadeRequestOptions]
  optimize: [payload: {
    start: GeocodeResult
    attractions: GeocodeResult[]
    categories: string[]
    weight: WeightKind
    closedLoop: boolean
    networkType: NetworkType
    stayMinutesPerStop: number
    stayMinutes: number[]
    maxDurationMin: number | null
  } & ShadeRequestOptions]
  replan: [payload: {
    points: GeocodeResult[]
    categories: string[]
    weight: WeightKind
    closedLoop: boolean
    networkType: NetworkType
    stayMinutesPerStop: number
    stayMinutes: number[]
    maxDurationMin: number | null
  } & ShadeRequestOptions]
  selectAlgorithm: [algorithm: AlgorithmName]
  shadeToggle: [enabled: boolean]
}>()

const mode = ref<PlannerMode>('endpoints')
const start = ref<GeocodeResult | null>(null)
const end = ref<GeocodeResult | null>(null)
const waypoints = ref<GeocodeResult[]>([])
const places = ref<GeocodeResult[]>([])
const returnToStart = ref(false)
interface RemovalStop {
  point: GeocodeResult
  name: string
  key: string
}

const weight = ref<WeightKind>('length')
const networkType = ref<NetworkType>('walk')
const stayMinutes = ref(0)
const shadeEnabled = ref(false)
const maxShadeDetour = ref(20)
const stayOverrides = ref<Record<string, number>>({})
const maxDurationInput = ref('')
const storedVisitDate = window.localStorage.getItem('zyourroad.visit-date')
const storedVisitStart = window.localStorage.getItem('zyourroad.visit-start')
const visitDate = ref(storedVisitDate || localDateInput())
const visitStart = ref(storedVisitStart || '09:00')
watch([visitDate, visitStart], ([date, start]) => {
  window.localStorage.setItem('zyourroad.visit-date', date)
  window.localStorage.setItem('zyourroad.visit-start', start)
})
const copied = ref(false)
const routeStops = ref<RemovalStop[]>([])
const removedStopKeys = ref<string[]>([])
const preserveRemoval = ref(false)
const hasAppliedRemoval = ref(false)
const startKey = ref(0)
const endKey = ref(0)
const waypointKey = ref(0)
const placeKey = ref(0)

function shadeRequestOptions(): ShadeRequestOptions {
  return {
    shadeEnabled: shadeEnabled.value,
    shadeLocalDatetime: shadeEnabled.value
      ? `${visitDate.value}T${visitStart.value}:00`
      : null,
    maxDetourPercent: maxShadeDetour.value,
  }
}

function toggleShadeMode() {
  shadeEnabled.value = !shadeEnabled.value
  emit('shadeToggle', shadeEnabled.value)
}

const categoryOptions = [
  { value: 'attraction', label: '景点' },
  { value: 'history', label: '历史' },
  { value: 'park', label: '公园' },
  { value: 'museum', label: '博物馆' },
  { value: 'hotel', label: '酒店' },
]
const selected = ref(['attraction', 'history', 'park'])

const distance = computed(() =>
  props.route ? `${(props.route.distance_m / 1000).toFixed(2)} km` : '—',
)
const timeLabel = computed(() => {
  if ((props.route?.total_stay_minutes ?? 0) > 0) return '总时间'
  if (props.route?.weight === 'time') return '预计时间'
  const mode = props.route?.network_type ?? networkType.value
  if (mode === 'bike') return '骑行时间'
  if (mode === 'drive') return '驾车时间'
  return '步行时间'
})
const duration = computed(() => {
  const current = props.route
  if (!current) return '—'
  const minutes = current.total_duration_min ?? current.estimated_duration_min
  return `${Math.round(minutes)} min`
})
const maxDuration = computed(() => {
  const value = Number(maxDurationInput.value)
  return Number.isFinite(value) && value > 0 ? value : null
})
const budgetText = computed(() => {
  const current = props.route
  if (!current?.max_duration_min) return ''
  const total = current.total_duration_min ?? current.estimated_duration_min
  if (current.within_budget === false) {
    const over = current.over_budget_min
      ?? Math.max(0, total - current.max_duration_min)
    return `超出总时长上限 ${Math.round(over)} 分钟`
  }
  return `距总时长上限还剩 ${Math.max(
    0,
    Math.round(current.max_duration_min - total),
  )} 分钟`
})
const budgetWarning = computed(() => props.route?.within_budget === false)
const routeStayText = computed(() => {
  const current = props.route
  if (!current) return ''
  const stays = current.stay_minutes_by_stop ?? []
  if ((current.total_stay_minutes ?? 0) <= 0) return ''
  if (stays.length) {
    const uniform = stays.every(
      (value) => Math.abs(value - stays[0]!) < 0.01,
    )
    if (uniform) {
      return `含每站停留 ${Math.round(stays[0]!)} 分钟；分段时间为纯通行时间。`
    }
    return `含各景点停留共 ${Math.round(
      current.total_stay_minutes ?? 0,
    )} 分钟；分段时间为纯通行时间。`
  }
  if ((current.stay_minutes_per_stop ?? 0) > 0) {
    return `含每站停留 ${current.stay_minutes_per_stop} 分钟；分段时间为纯通行时间。`
  }
  return ''
})

interface ClosureWarning {
  key: string
  name: string
  message: string
}

type ScheduleState =
  | 'open'
  | 'closed'
  | 'before-open'
  | 'over-close'
  | 'weekday-closed'
  | 'unknown'
  | 'return'

interface ScheduleInfo {
  opening_hours?: string | null
  scenic_note?: string | null
  suggested_stay_minutes?: number | null
}

interface ScheduleRow {
  key: string
  kind: 'start' | 'stop' | 'return'
  name: string
  arrival: number
  stay: number
  departure: number
  info?: ScheduleInfo
  state: ScheduleState
  stateText: string
  warning?: string
}

const WEEKDAY_TEXT = ['', '一', '二', '三', '四', '五', '六', '日']

function assessSchedule(
  info: ScheduleInfo | undefined,
  weekday: number | null,
  arrival: number,
  stay: number,
  name: string,
  verb: '出发' | '到达',
) {
  if (!info) {
    return { state: 'unknown' as const, stateText: '未收录' }
  }
  const closedDays = parseClosedWeekdays(info.scenic_note)
  if (weekday !== null && closedDays.includes(weekday)) {
    return {
      state: 'weekday-closed' as const,
      stateText: `周${WEEKDAY_TEXT[weekday]}闭馆`,
      warning: `${name} 周${WEEKDAY_TEXT[weekday]}闭馆，计划 ${formatClock(arrival)} ${verb}。`,
    }
  }
  const range = parseOpeningRange(info.opening_hours)
  if (!range) {
    if (info.opening_hours?.includes('全天')) {
      return { state: 'open' as const, stateText: '全天开放' }
    }
    return { state: 'unknown' as const, stateText: '时间未收录' }
  }
  if (arrival < range.open) {
    return {
      state: 'before-open' as const,
      stateText: '未开放',
      warning: `${name} 计划 ${formatClock(arrival)} ${verb}，${info.opening_hours} 才开放。`,
    }
  }
  if (arrival >= range.close) {
    return {
      state: 'closed' as const,
      stateText: '已闭馆',
      warning: `${name} 计划 ${formatClock(arrival)} ${verb}，已闭馆（${info.opening_hours}）。`,
    }
  }
  if (stay > 0 && arrival + stay > range.close) {
    return {
      state: 'over-close' as const,
      stateText: '超出闭馆',
      warning: `${name} 计划游览到 ${formatClock(arrival + stay)}，超过闭馆时间 ${formatClock(range.close)}。`,
    }
  }
  return { state: 'open' as const, stateText: '开放' }
}

const scheduleRows = computed<ScheduleRow[]>(() => {
  const current = props.route
  if (!current || !visitStart.value) return []
  const startMinutes = parseClock(visitStart.value)
  if (startMinutes === null) return []
  const weekday = isoWeekday(visitDate.value)
  const names = currentStopNames(current)
  const stays = current.stay_minutes_by_stop ?? []
  const stops = current.visited_points.slice(1)
  const rows: ScheduleRow[] = []
  const origin = current.visited_points[0]
  const originName = names[0] ?? '起点'
  if (origin) {
    const info = findStayInfo(origin, originName)
    const assessment = assessSchedule(
      info,
      weekday,
      startMinutes,
      0,
      originName,
      '出发',
    )
    rows.push({
      key: 'start',
      kind: 'start',
      name: originName,
      arrival: startMinutes,
      stay: 0,
      departure: startMinutes,
      info,
      ...assessment,
    })
  }
  let elapsed = 0
  for (let index = 0; index < stops.length; index += 1) {
    const segment = current.segments[index]
    if (!segment) break
    elapsed += segment.duration_min ?? 0
    const arrival = startMinutes + elapsed
    const stay = stays[index] ?? current.stay_minutes_per_stop ?? 0
    const name = names[index + 1] ?? `地点${index + 2}`
    const info = findStayInfo(stops[index]!, name)
    const assessment = assessSchedule(info, weekday, arrival, stay, name, '到达')
    rows.push({
      key: `stop-${index}`,
      kind: 'stop',
      name,
      arrival,
      stay,
      departure: arrival + stay,
      info,
      ...assessment,
    })
    elapsed += stay
  }
  if (current.closed_loop || isClosedRoute.value) {
    const returnSegment = current.segments[stops.length]
    if (returnSegment) {
      const arrival = startMinutes + elapsed + (returnSegment.duration_min ?? 0)
      rows.push({
        key: 'return',
        kind: 'return',
        name: `返回 ${originName}`,
        arrival,
        stay: 0,
        departure: arrival,
        state: 'return',
        stateText: '返程',
      })
    }
  }
  return rows
})

const closureWarnings = computed<ClosureWarning[]>(() =>
  scheduleRows.value
    .filter((row): row is ScheduleRow & { warning: string } => Boolean(row.warning))
    .map((row) => ({
      key: row.key,
      name: row.name,
      message: row.warning,
    })),
)

const scheduleSummary = computed(() => {
  const current = props.route
  const rows = scheduleRows.value
  if (!current || !rows.length) return ''
  const end = rows[rows.length - 1]!.departure
  return `预计 ${formatClock(end)} 结束 · 总时长 ${Math.round(
    current.total_duration_min ?? current.estimated_duration_min,
  )} 分钟`
})

function scheduleTime(row: ScheduleRow) {
  if (row.kind === 'start') return `${formatClock(row.arrival)} 出发`
  if (row.kind === 'return') return `${formatClock(row.arrival)} 返程`
  return `${formatClock(row.arrival)} → ${formatClock(row.departure)}`
}

function scheduleStay(row: ScheduleRow) {
  return row.stay > 0 ? `${Math.round(row.stay)} 分钟` : '—'
}

function scheduleSuggestion(row: ScheduleRow) {
  if (row.kind !== 'stop' || !row.info?.suggested_stay_minutes) return ''
  const suggested = Math.round(row.info.suggested_stay_minutes)
  return suggested !== Math.round(row.stay) ? `建议 ${suggested}` : ''
}

function scheduleText(row: ScheduleRow) {
  if (row.kind === 'start') return `${row.name} ${formatClock(row.arrival)} 出发`
  if (row.kind === 'return') return `${row.name} ${formatClock(row.arrival)} 返程`
  const stay = row.stay > 0 ? `，停留 ${Math.round(row.stay)} 分钟` : ''
  return `${row.name} ${formatClock(row.arrival)} 到达${stay}，${formatClock(
    row.departure,
  )} 离开（${row.stateText}）`
}


function findStayInfo(point: Coordinate, name: string) {
  return activePoints.value.find((item) => sameCoordinate(item, point))
    ?? props.routeStopInfo?.find((item) => sameCoordinate(item, point))
    ?? props.pois?.find((item) => sameCoordinate(item, point))
    ?? activePoints.value.find((item) => shortName(item) === name)
    ?? props.routeStopInfo?.find((item) => shortName(item) === name)
    ?? props.pois?.find((item) => item.name === name)
}

function parseClock(value: string): number | null {
  const match = value.match(/^(\d{1,2}):(\d{2})$/)
  if (!match) return null
  const hours = Number(match[1])
  const minutes = Number(match[2])
  if (hours > 23 || minutes > 59) return null
  return hours * 60 + minutes
}

function formatClock(value: number): string {
  const normalized = ((Math.round(value) % 1440) + 1440) % 1440
  const hours = Math.floor(normalized / 60).toString().padStart(2, '0')
  const minutes = (normalized % 60).toString().padStart(2, '0')
  return `${hours}:${minutes}`
}

function isoWeekday(value: string): number | null {
  if (!value) return null
  const date = new Date(`${value}T12:00:00`)
  if (Number.isNaN(date.getTime())) return null
  const day = date.getDay()
  return day === 0 ? 7 : day
}

function parseClosedWeekdays(note?: string | null): number[] {
  const map: Record<string, number> = {
    一: 1,
    二: 2,
    三: 3,
    四: 4,
    五: 5,
    六: 6,
    日: 7,
    天: 7,
  }
  const result: number[] = []
  for (const match of (note ?? '').matchAll(/周([一二三四五六日天])闭馆/g)) {
    const day = map[match[1]!]
    if (day && !result.includes(day)) result.push(day)
  }
  return result
}

function parseOpeningRange(value?: string | null) {
  if (!value || value.includes('全天')) return null
  const match = value.match(/(\d{1,2}):(\d{2})\s*[-–—]\s*(\d{1,2}):(\d{2})/)
  if (!match) return null
  return {
    open: Number(match[1]) * 60 + Number(match[2]),
    close: Number(match[3]) * 60 + Number(match[4]),
  }
}

function localDateInput(date = new Date()) {
  const offset = date.getTimezoneOffset()
  return new Date(date.getTime() - offset * 60000).toISOString().slice(0, 10)
}
const transportUnavailable = computed(
  () => Boolean(props.demoOnly) && networkType.value !== 'walk',
)
const activePoints = computed(() =>
  mode.value === 'endpoints'
    ? [start.value, ...waypoints.value, end.value].filter(
        (point): point is GeocodeResult => point !== null,
      )
    : places.value,
)
const stayConfigPoints = computed(() => {
  const points = activePoints.value
  if (points.length < 2) return []
  const first = points[0]!
  return points.slice(1).filter((point) => !sameCoordinate(point, first))
})

function stayKey(point: Coordinate) {
  return `${point.latitude.toFixed(6)},${point.longitude.toFixed(6)}`
}

function effectiveStay(point: Coordinate) {
  const value = stayOverrides.value[stayKey(point)]
  return typeof value === 'number' && Number.isFinite(value)
    ? value
    : normalizedStayMinutes()
}

function setStay(point: Coordinate, event: Event) {
  const input = event.target as HTMLInputElement
  const key = stayKey(point)
  if (input.value.trim() === '') {
    const next = { ...stayOverrides.value }
    delete next[key]
    stayOverrides.value = next
    return
  }
  const value = Number(input.value)
  if (!Number.isFinite(value)) return
  stayOverrides.value = {
    ...stayOverrides.value,
    [key]: Math.min(1440, Math.max(0, value)),
  }
}

function applyStaySuggestion(point: GeocodeResult) {
  const suggested = point.suggested_stay_minutes
  if (!suggested) return
  const key = stayKey(point)
  if (stayOverrides.value[key] !== undefined) return
  stayOverrides.value = { ...stayOverrides.value, [key]: suggested }
}

function resetStayOverrides() {
  stayOverrides.value = {}
}
const canSubmit = computed(() =>
  mode.value === 'endpoints'
    ? Boolean(start.value && end.value)
    : places.value.length >= 2,
)
const optimizeSelection = computed(() => {
  if (mode.value === 'endpoints') {
    if (!start.value) return null
    const attractions: GeocodeResult[] = []
    waypoints.value.forEach((point) => addUnique(attractions, point))
    if (end.value && !sameLocation(start.value, end.value)) {
      addUnique(attractions, end.value)
    }
    return { start: start.value, attractions }
  }
  const [first, ...rest] = places.value
  if (!first) return null
  const attractions: GeocodeResult[] = []
  rest.forEach((point) => addUnique(attractions, point))
  return { start: first, attractions }
})
const canOptimize = computed(() => {
  const count = optimizeSelection.value?.attractions.length ?? 0
  return count >= 2 && count <= 15
})
const selectedSolution = computed(() =>
  props.comparison?.algorithms.find((item) => item.algorithm === props.selectedAlgorithm) ?? null,
)
const maxSnapDistance = computed(() => {
  const distances = props.comparison?.snap.map((item) => item.snap_distance_m) ?? []
  if (!distances.length) return null
  return Math.max(...distances).toFixed(0)
})

const isClosedRoute = computed(() => {
  const current = props.route
  if (!current) return false
  if (current.closed_loop) return true
  const points = current.visited_points
  return Boolean(
    points.length > 1
    && sameCoordinate(points[0]!, points[points.length - 1]!),
  )
})

function buildRouteStops(current: RouteResult | null): RemovalStop[] {
  if (!current) return []
  const unique: Coordinate[] = []
  current.visited_points.forEach((point) => {
    const previous = unique[unique.length - 1]
    if (!previous || !sameCoordinate(previous, point)) unique.push(point)
  })
  if (unique.length > 1 && sameCoordinate(unique[0]!, unique[unique.length - 1]!)) {
    unique.pop()
  }

  const solution = selectedSolution.value
  const startName = props.comparison?.snap[0]?.name
  let names: string[]
  if (solution && startName && solution.names.length === unique.length - 1) {
    names = [startName, ...solution.names]
  } else {
    names = unique.map((point, index) => {
      const matched = activePoints.value.find((item) => sameCoordinate(item, point))
        ?? props.routeStopInfo?.find((item) => sameCoordinate(item, point))
      if (matched) return shortName(matched)
      const poi = props.pois?.find((item) => sameCoordinate(item, point))
      return poi?.name ?? `地点${index + 1}`
    })
  }

  return unique.map((point, index) => {
    const active = activePoints.value.find((item) => sameCoordinate(item, point))
      ?? props.routeStopInfo?.find((item) => sameCoordinate(item, point))
    const poi = active
      ? undefined
      : props.pois?.find((item) => sameCoordinate(item, point))
    const name = names[index]!
    return {
      point: {
        query: active?.query ?? poi?.name ?? name,
        display_name: active?.display_name ?? poi?.name ?? name,
        latitude: point.latitude,
        longitude: point.longitude,
        suggested_stay_minutes:
          active?.suggested_stay_minutes ?? poi?.suggested_stay_minutes,
        opening_hours: active?.opening_hours ?? poi?.opening_hours,
        scenic_area: active?.scenic_area ?? poi?.scenic_area,
        scenic_note: active?.scenic_note ?? poi?.scenic_note,
      },
      name,
      key: `${index}-${point.latitude.toFixed(6)}-${point.longitude.toFixed(6)}`,
    }
  })
}

const remainingStops = computed(() =>
  routeStops.value.filter((stop) => !removedStopKeys.value.includes(stop.key)),
)
const removedCount = computed(() => removedStopKeys.value.length)

watch(() => props.route, (current) => {
  if (preserveRemoval.value) {
    preserveRemoval.value = false
    return
  }
  routeStops.value = buildRouteStops(current)
  removedStopKeys.value = []
  hasAppliedRemoval.value = false
}, { immediate: true })

// If a replan fails, the route watcher never consumes preserveRemoval. Clear it
// shortly after loading ends so a later external plan rebuilds the base list.
watch(() => props.loading, (loading) => {
  if (loading) return
  window.setTimeout(() => {
    preserveRemoval.value = false
  }, 250)
})

function toggleRemoval(key: string) {
  removedStopKeys.value = removedStopKeys.value.includes(key)
    ? removedStopKeys.value.filter((item) => item !== key)
    : [...removedStopKeys.value, key]
}

function clearRemoval() {
  removedStopKeys.value = []
}

function applyRemoval() {
  const remaining = remainingStops.value
  if (props.loading || remaining.length < 2) return
  if (!removedCount.value && !hasAppliedRemoval.value) return
  const points = remaining.map((stop) => stop.point)
  const restoringAll = removedCount.value === 0
  const closed = isClosedRoute.value
  if (mode.value === 'places') {
    places.value = points
    returnToStart.value = closed
  } else {
    start.value = points[0]!
    end.value = closed ? points[0]! : points[points.length - 1]!
    waypoints.value = closed ? points.slice(1) : points.slice(1, -1)
    startKey.value += 1
    endKey.value += 1
  }
  waypointKey.value += 1
  placeKey.value += 1
  preserveRemoval.value = true
  hasAppliedRemoval.value = !restoringAll
  emit('replan', {
    points,
    categories: selected.value.length ? selected.value : ['attraction'],
    weight: weight.value,
    closedLoop: closed,
    networkType: networkType.value,
    stayMinutesPerStop: normalizedStayMinutes(),
    stayMinutes: points.map((point, index) =>
      index === 0 || sameCoordinate(point, points[0]!)
        ? 0
        : effectiveStay(point),
    ),
    maxDurationMin: maxDuration.value,
    ...shadeRequestOptions(),
  })
  // If the request fails, the route watcher never consumes the flag. Clear it
  // later so a future external plan does not skip rebuilding the base list.
  window.setTimeout(() => {
    preserveRemoval.value = false
  }, 120_000)
}

function sameLocation(first: GeocodeResult, second: GeocodeResult) {
  return sameCoordinate(first, second)
}

function sameCoordinate(first: Coordinate, second: Coordinate) {
  return (
    Math.abs(first.latitude - second.latitude) < 0.000001
    && Math.abs(first.longitude - second.longitude) < 0.000001
  )
}


function networkLabel(value: NetworkType | undefined) {
  if (value === 'bike') return '骑行'
  if (value === 'drive') return '驾车'
  return '步行'
}

function normalizedStayMinutes() {
  const value = Number(stayMinutes.value)
  return Number.isFinite(value) && value > 0 ? value : 0
}
function addUnique(target: GeocodeResult[], location: GeocodeResult) {
  if (!target.some((item) => sameLocation(item, location))) target.push(location)
}

function shortName(location: GeocodeResult) {
  return location.display_name.split(',')[0] ?? location.display_name
}

function clearEndpoint(kind: 'start' | 'end') {
  if (kind === 'start') {
    start.value = null
    startKey.value += 1
  } else {
    end.value = null
    endKey.value += 1
  }
}

function addWaypoint(location: GeocodeResult) {
  addUnique(waypoints.value, location)
  applyStaySuggestion(location)
}

function addPlace(location: GeocodeResult) {
  addUnique(places.value, location)
  applyStaySuggestion(location)
}

function addPoi(poi: PoiFeature) {
  const location: GeocodeResult = {
    query: poi.name,
    display_name: poi.name,
    latitude: poi.latitude,
    longitude: poi.longitude,
    suggested_stay_minutes: poi.suggested_stay_minutes,
    opening_hours: poi.opening_hours,
    scenic_area: poi.scenic_area,
    scenic_note: poi.scenic_note,
  }
  if (mode.value === 'places') addPlace(location)
  else addWaypoint(location)
}

function selectStart(location: GeocodeResult) {
  start.value = location
}

function selectEnd(location: GeocodeResult) {
  end.value = location
  applyStaySuggestion(location)
}

function movePoint(list: GeocodeResult[], index: number, direction: -1 | 1) {
  const target = index + direction
  if (target < 0 || target >= list.length) return
  const copy = [...list]
  ;[copy[index], copy[target]] = [copy[target]!, copy[index]!]
  if (list === places.value) places.value = copy
  else waypoints.value = copy
}

function toggleCategory(value: string) {
  selected.value = selected.value.includes(value)
    ? selected.value.filter((item) => item !== value)
    : [...selected.value, value]
}

function segmentText(index: number, distanceM: number, durationMin?: number) {
  const distance = `${(distanceM / 1000).toFixed(2)} km`
  const duration = durationMin === undefined ? '' : ` · ${Math.round(durationMin)} min`
  const solution = selectedSolution.value
  const startName = props.comparison?.snap[0]?.name
  if (!solution || !startName || index > solution.names.length) {
    return `第 ${index + 1} 段 ${distance}${duration}`
  }
  const from = index === 0 ? startName : solution.names[index - 1]
  const to = index >= solution.names.length ? startName : solution.names[index]
  return `${from} → ${to} ${distance}${duration}`
}

function formatGap(value: number | null) {
  if (value === null) return '无精确解'
  return `${value.toFixed(2)}%`
}

function formatCost(item: OptimizeResult['algorithms'][number]) {
  if (item.cost_unit === 's') return `${(item.cost / 60).toFixed(1)} min`
  return `${(item.cost / 1000).toFixed(2)} km`
}

function routeNames() {
  const startName = props.comparison?.snap[0]?.name ?? '起点'
  const names = selectedSolution.value?.names ?? []
  return [startName, ...names]
}

function exportComparison() {
  if (!props.comparison) return
  downloadText(
    `zyourroad-${exportStamp()}-compare.csv`,
    comparisonCsv(props.comparison),
    'text/csv;charset=utf-8',
  )
}

function exportPairs() {
  if (!props.comparison) return
  downloadText(
    `zyourroad-${exportStamp()}-pairs.csv`,
    pairsCsv(props.comparison),
    'text/csv;charset=utf-8',
  )
}

function exportGeoJson() {
  if (!props.route) return
  downloadText(
    `zyourroad-${exportStamp()}-route.geojson`,
    routeGeoJson(props.route, routeNames()),
    'application/geo+json;charset=utf-8',
  )
}

function exportGpx() {
  if (!props.route) return
  downloadText(
    `zyourroad-${exportStamp()}-route.gpx`,
    routeGpx(props.route),
    'application/gpx+xml;charset=utf-8',
  )
}

function summaryText() {
  const current = props.route
  if (!current) return ''
  const names = currentStopNames(current)
  const closed = current.closed_loop || isClosedRoute.value
  const segments = current.segments.map((segment) =>
    segmentText(segment.index, segment.distance_m, segment.duration_min),
  )
  const stays = current.stay_minutes_by_stop ?? []
  const uniformStay = stays.length > 0
    && stays.every((value) => Math.abs(value - stays[0]!) < 0.01)
  const stayLines = stays.length
    ? uniformStay
      ? [`每站停留：${Math.round(stays[0]!)} 分钟`]
      : [
          `各站停留：${stays
            .map((value, index) =>
              `${names[index + 1] ?? `地点${index + 2}`} ${Math.round(value)} 分钟`,
            )
            .join('、')}`,
        ]
    : [`每站停留：${Math.round(current.stay_minutes_per_stop ?? 0)} 分钟`]
  return [
    'ZYourRoad 路线摘要',
    `出行方式：${networkLabel(current.network_type)}`,
    `优化口径：${current.weight === 'time' ? '时间优先' : '距离优先'}`,
    `行程模型：${closed ? '闭环' : '开放'}`,
    `总距离：${(current.distance_m / 1000).toFixed(2)} km`,
    `纯通行时间：${Math.round(current.estimated_duration_min)} 分钟`,
    ...stayLines,
    `总时长：${Math.round(
      current.total_duration_min ?? current.estimated_duration_min,
    )} 分钟`,
    ...(current.max_duration_min
      ? [
          `总时长上限：${Math.round(current.max_duration_min)} 分钟；${
            current.within_budget === false
              ? `超出 ${Math.round(current.over_budget_min ?? 0)} 分钟`
              : '在预算内'
          }`,
        ]
      : []),
    ...(scheduleRows.value.length
      ? ['游览时刻表：', ...scheduleRows.value.map(scheduleText)]
      : []),
    ...closureWarnings.value.map((warning) => `开放提示：${warning.message}`),
    `顺序：${names.join(' → ')}`,
    ...(segments.length ? ['分段：', ...segments] : []),
  ].join('\n')
}

function currentStopNames(current: RouteResult): string[] {
  const unique: Coordinate[] = []
  current.visited_points.forEach((point) => {
    const previous = unique[unique.length - 1]
    if (!previous || !sameCoordinate(previous, point)) unique.push(point)
  })
  if (
    unique.length > 1
    && sameCoordinate(unique[0]!, unique[unique.length - 1]!)
  ) {
    unique.pop()
  }
  return unique.map((point, index) => {
    const stop = routeStops.value.find((item) => sameCoordinate(item.point, point))
    if (stop) return stop.name
    const matched = activePoints.value.find((item) => sameCoordinate(item, point))
      ?? props.routeStopInfo?.find((item) => sameCoordinate(item, point))
    if (matched) return shortName(matched)
    const poi = props.pois?.find((item) => sameCoordinate(item, point))
    return poi?.name ?? `地点${index + 1}`
  })
}

async function copySummary() {
  const text = summaryText()
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
  } catch {
    const area = document.createElement('textarea')
    area.value = text
    area.style.position = 'fixed'
    area.style.opacity = '0'
    document.body.appendChild(area)
    area.select()
    document.execCommand('copy')
    area.remove()
  }
  copied.value = true
  window.setTimeout(() => {
    copied.value = false
  }, 1600)
}

function submitOptimize() {
  if (
    !canOptimize.value
    || props.loading
    || props.optimizing
    || transportUnavailable.value
  ) return
  const selection = optimizeSelection.value
  if (!selection) return
  const closedLoop = (mode.value === 'places' && returnToStart.value)
    || (
      mode.value === 'endpoints'
      && Boolean(start.value && end.value && sameLocation(start.value, end.value))
    )
  emit('optimize', {
    start: selection.start,
    attractions: selection.attractions,
    categories: selected.value.length ? selected.value : ['attraction'],
    weight: weight.value,
    stayMinutesPerStop: normalizedStayMinutes(),
    stayMinutes: selection.attractions.map((point) => effectiveStay(point)),
    maxDurationMin: maxDuration.value,
    closedLoop,
    networkType: networkType.value,
    ...shadeRequestOptions(),
  })
}

function submit() {
  if (!canSubmit.value || props.loading || transportUnavailable.value) return
  const points = [...activePoints.value]
  if (mode.value === 'places' && returnToStart.value && points[0]) {
    points.push(points[0])
  }
  emit('plan', {
    stayMinutes: points.map((point, index) =>
      index === 0 || sameCoordinate(point, points[0]!)
        ? 0
        : effectiveStay(point),
    ),
    stayMinutesPerStop: normalizedStayMinutes(),
    maxDurationMin: maxDuration.value,
    points,
    categories: selected.value.length ? selected.value : ['attraction'],
    networkType: networkType.value,
    weight: weight.value,
    closedLoop: mode.value === 'places' && returnToStart.value,
    ...shadeRequestOptions(),
  })
}

function exposedRouteNames() {
  return props.route ? currentStopNames(props.route) : []
}

defineExpose({ addPoi, routeNames: exposedRouteNames })
</script>

<template>
  <section class="glass-panel planner-panel">
    <div class="panel-kicker">
      <span class="pulse-dot" />
      OSM LIVE PLANNER
    </div>
    <div class="panel-title-row">
      <div>
        <h1>探索你的城市轨迹</h1>
        <p>真实路网 · 动态POI · 可验证路线</p>
      </div>
      <div class="compass-orbit">
        <Compass :size="24" />
      </div>
    </div>

    <div class="planner-mode">
      <button
        type="button"
        :class="{ active: mode === 'endpoints' }"
        @click="mode = 'endpoints'"
      >
        <MapPinned :size="14" />
        起终点模式
      </button>
      <button
        type="button"
        :class="{ active: mode === 'places' }"
        @click="mode = 'places'"
      >
        <ListPlus :size="14" />
        自由选点
      </button>
    </div>

    <div v-if="mode === 'endpoints'" class="planner-fields">
      <div class="planner-field">
        <span class="field-label">起点</span>
        <LocationSearchInput
          :key="`start-${startKey}`"
          icon="pin"
          placeholder="搜索并选择起点"
          @select="selectStart"
        />
        <div v-if="start" class="selected-location">
          <span>{{ shortName(start) }}</span>
          <button type="button" aria-label="清除起点" @click="clearEndpoint('start')">
            <X :size="12" />
          </button>
        </div>
      </div>

      <div class="planner-field">
        <span class="field-label">终点</span>
        <LocationSearchInput
          :key="`end-${endKey}`"
          icon="pin"
          placeholder="搜索并选择终点"
          @select="selectEnd"
        />
        <div v-if="end" class="selected-location selected-location--end">
          <span>{{ shortName(end) }}</span>
          <button type="button" aria-label="清除终点" @click="clearEndpoint('end')">
            <X :size="12" />
          </button>
        </div>
      </div>

      <div class="planner-field">
        <span class="field-label">途经点（可选）</span>
        <LocationSearchInput
          :key="`waypoint-${waypointKey}`"
          placeholder="搜索景点，或从地图POI卡片加入"
          @select="addWaypoint"
        />
        <div v-if="waypoints.length" class="stop-list">
          <div
            v-for="(point, index) in waypoints"
            :key="`${point.latitude}-${point.longitude}`"
            class="stop-item"
          >
            <b>{{ index + 1 }}</b>
            <span>{{ shortName(point) }}</span>
            <button type="button" :disabled="index === 0" @click="movePoint(waypoints, index, -1)">
              <ArrowUp :size="11" />
            </button>
            <button
              type="button"
              :disabled="index === waypoints.length - 1"
              @click="movePoint(waypoints, index, 1)"
            >
              <ArrowDown :size="11" />
            </button>
            <button type="button" @click="waypoints.splice(index, 1)">
              <X :size="11" />
            </button>
          </div>
        </div>
      </div>
    </div>

    <div v-else class="planner-fields">
      <div class="free-mode-hint">
        不需要预设起终点。搜索或点击地图POI加入至少2个地点，再按列表顺序连接。
      </div>
      <div class="planner-field">
        <span class="field-label">添加游览地点</span>
        <LocationSearchInput
          :key="`place-${placeKey}`"
          placeholder="例如：断桥残雪、苏堤春晓"
          @select="addPlace"
        />
      </div>
      <div class="stop-list stop-list--free">
        <div
          v-for="(point, index) in places"
          :key="`${point.latitude}-${point.longitude}`"
          class="stop-item"
        >
          <b>{{ index + 1 }}</b>
          <span>{{ shortName(point) }}</span>
          <button type="button" :disabled="index === 0" @click="movePoint(places, index, -1)">
            <ArrowUp :size="11" />
          </button>
          <button
            type="button"
            :disabled="index === places.length - 1"
            @click="movePoint(places, index, 1)"
          >
            <ArrowDown :size="11" />
          </button>
          <button type="button" @click="places.splice(index, 1)">
            <X :size="11" />
          </button>
        </div>
        <div v-if="!places.length" class="stop-list__empty">
          还没有选点，也可以在地图上点击POI后加入
        </div>
      </div>
      <label class="loop-option">
        <input v-model="returnToStart" type="checkbox" />
        <RotateCcw :size="13" />
        最后返回第一个地点，生成闭环
      </label>
    </div>

    <div class="category-section">
      <span class="field-label">地图显示的POI</span>
      <div class="category-grid">
        <button
          v-for="option in categoryOptions"
          :key="option.value"
          type="button"
          class="category-chip"
          :class="{ active: selected.includes(option.value) }"
          @click="toggleCategory(option.value)"
        >
          {{ option.label }}
        </button>
      </div>
    </div>

    <div class="weight-section">
      <span class="field-label">出行方式</span>
      <div class="weight-toggle weight-toggle--three">
        <button
          type="button"
          :class="{ active: networkType === 'walk' }"
          @click="networkType = 'walk'"
        >
          步行
        </button>
        <button
          type="button"
          :class="{ active: networkType === 'bike' }"
          @click="networkType = 'bike'"
        >
          骑行
        </button>
        <button
          type="button"
          :class="{ active: networkType === 'drive' }"
          @click="networkType = 'drive'"
        >
          驾车
        </button>
      </div>
      <p class="optimize-hint">
        {{
          transportUnavailable
            ? '当前只有西湖步行演示数据；恢复北京、上海或浙江离线包后会自动启用骑行和驾车。'
            : networkType === 'walk'
              ? '西湖演示数据包含完整步行路网。'
              : '骑行/驾车会使用离线城市包或在线 OSM 数据，首次可能较慢。'
        }}
      </p>
    </div>

    <div class="weight-section">
      <span class="field-label">路线代价口径</span>
      <div class="weight-toggle">
        <button
          type="button"
          :class="{ active: weight === 'length' }"
          @click="weight = 'length'"
        >
          距离优先
        </button>
        <button
          type="button"
          :class="{ active: weight === 'time' }"
          @click="weight = 'time'"
        >
          时间优先
        </button>
      </div>
      <p class="optimize-hint">
        {{
          weight === 'time'
            ? '按道路等级估速选择路径，不是实时路况；结果同时报告公里数。'
            : '按路网长度最短选择路径；预计时间由同一路径的道路等级估速得到。'
        }}
      </p>
    </div>

    <div class="shade-section" :class="{ active: shadeEnabled }">
      <button
        class="shade-toggle"
        type="button"
        :aria-pressed="shadeEnabled"
        @click="toggleShadeMode"
      >
        <span class="shade-toggle__icon">
          <SunMedium :size="17" />
        </span>
        <span class="shade-toggle__copy">
          <strong>阴凉优先</strong>
          <small>开启后同时显示原路线与建筑阴影较多的路线</small>
        </span>
        <span class="shade-switch"><i /></span>
      </button>
      <div v-if="shadeEnabled" class="shade-options">
        <label>
          <span>允许额外绕行</span>
          <strong>{{ maxShadeDetour }}%</strong>
          <input
            v-model.number="maxShadeDetour"
            type="range"
            min="0"
            max="50"
            step="5"
          />
        </label>
        <p class="optimize-hint">
          使用上方游览日期与开始时间计算太阳位置。开启后地图同时显示
          原路线（琥珀色虚线）和阴凉优先路线（绿色实线）。
        </p>
      </div>
    </div>

    <div class="weight-section">
      <span class="field-label">停留与预算</span>
      <div class="stay-grid">
        <label>
          <span>每站停留（分钟）</span>
          <input
            v-model.number="stayMinutes"
            type="number"
            min="0"
            step="5"
          />
        </label>
        <label>
          <span>总时长上限（分钟）</span>
          <input
            v-model="maxDurationInput"
            type="number"
            min="1"
            step="10"
            placeholder="不限"
          />
        </label>
      </div>
      <p class="optimize-hint">
        总时长 = 路网通行时间 + 每站停留时间；总时长上限留空表示不限。
      </p>
      <div v-if="stayConfigPoints.length" class="stay-config">
        <div class="stay-config__head">
          <span>各景点停留</span>
          <button type="button" @click="resetStayOverrides">
            全部使用统一值
          </button>
        </div>
        <label
          v-for="point in stayConfigPoints"
          :key="stayKey(point)"
          class="stay-config__row"
          :title="point.scenic_note || undefined"
        >
          <span class="stay-config__name">{{ shortName(point) }}</span>
          <small
            v-if="
              point.suggested_stay_minutes
                || point.opening_hours
                || point.scenic_note
            "
          >
            <template v-if="point.suggested_stay_minutes">
              建议 {{ point.suggested_stay_minutes }} 分钟
            </template>
            <template v-if="point.opening_hours">
              · {{ point.opening_hours }}
            </template>
            <template v-if="point.scenic_note">
              · {{ point.scenic_note }}
            </template>
          </small>
          <input
            type="number"
            min="0"
            max="1440"
            step="5"
            :value="effectiveStay(point)"
            @change="setStay(point, $event)"
          />
        </label>
        <p class="optimize-hint">
          未单独设置的景点使用上方统一值；修改后重新规划生效。
        </p>
      </div>
    </div>

    <div class="weight-section">
      <span class="field-label">游览时间</span>
      <div class="stay-grid">
        <label>
          <span>游览日期</span>
          <input v-model="visitDate" type="date" />
        </label>
        <label>
          <span>开始时间</span>
          <input v-model="visitStart" type="time" />
        </label>
      </div>
      <p class="optimize-hint">
        用于检查景点开放时间和周几闭馆；只做提示，不会拒绝路线。
      </p>
    </div>

    <button
      class="plan-button"
      type="button"
      :disabled="loading || !canSubmit || transportUnavailable"
      @click="submit"
    >
      <span class="button-shine" />
      <Sparkles v-if="!loading" :size="18" />
      <span v-else class="spinner" />
      {{
        loading
          ? '正在穿行真实路网…'
          : transportUnavailable
            ? '当前仅有步行演示数据'
            : canSubmit
              ? `连接 ${activePoints.length} 个地点`
              : mode === 'places'
                ? '请至少选择2个地点'
                : '请选择起点和终点'
      }}
    </button>

    <button
      class="optimize-button"
      type="button"
      :disabled="props.loading || props.optimizing || !canOptimize || transportUnavailable"
      @click="submitOptimize"
    >
      <span v-if="props.optimizing" class="spinner spinner--blue" />
      {{
        props.optimizing
          ? '正在计算代价矩阵…'
          : transportUnavailable
            ? '骑行/驾车需要离线或在线数据'
            : canOptimize
              ? '优化访问顺序'
              : '优化需要起点和2至15个景点'
      }}
    </button>
    <p class="optimize-hint">
      {{
        mode === 'places' && returnToStart
          ? '固定起点、最后回到起点的闭环行程。'
          : '固定起点的开放行程，不返回起点。'
      }}
      终点和途经点都作为待排序景点；当前为
      {{ weight === 'time' ? '时间口径' : '距离口径' }}。
    </p>

    <div v-if="comparison?.algorithms.length" class="comparison">
      <div class="comparison-head">
        <span>
          {{ networkLabel(comparison.network_type) }} ·
          {{ comparison.weight === 'time' ? '时间口径' : '距离口径' }}
          · {{ comparison.closed_loop ? '闭环' : '开放' }}
        </span>
        <span>
          {{ comparison.cache_hit ? '缓存命中' : '矩阵构建' }}
          {{ comparison.matrix_elapsed_ms.toFixed(0) }} ms
        </span>
      </div>
      <p
        v-if="comparison.stay_minutes_per_stop || comparison.max_duration_min"
        class="optimize-hint"
      >
        每站停留 {{ comparison.stay_minutes_per_stop ?? 0 }} 分钟
        <template v-if="comparison.max_duration_min">
          ，总时长上限 {{ comparison.max_duration_min }} 分钟
        </template>
        <template v-if="comparison.within_budget === false">
          ；最优方案超出 {{ (comparison.over_budget_min ?? 0).toFixed(0) }} 分钟
        </template>
      </p>
      <button
        v-for="item in comparison.algorithms"
        :key="item.algorithm"
        type="button"
        class="comparison-row"
        :class="{ active: item.algorithm === selectedAlgorithm }"
        @click="emit('selectAlgorithm', item.algorithm)"
      >
        <strong>{{ item.label }}</strong>
        <span>{{ formatCost(item) }}</span>
        <span>{{ item.elapsed_ms.toFixed(1) }} ms</span>
        <span>Gap {{ formatGap(item.gap_percent) }}</span>
        <small>{{ item.names.join(' → ') }}</small>
        <small
          v-if="
            (comparison.stay_minutes_per_stop || comparison.max_duration_min)
            && item.total_duration_min !== null
            && item.total_duration_min !== undefined
          "
        >
          含停留总时长 {{ item.total_duration_min.toFixed(0) }} min
          <template v-if="item.within_budget === false">
            · 超出上限 {{ (item.over_budget_min ?? 0).toFixed(0) }} 分钟
          </template>
        </small>
        <small v-if="item.improvement_percent !== null">
          2-opt 改进 {{ item.improvement_percent.toFixed(2) }}%
        </small>
      </button>
      <p class="optimize-hint">
        路网距离 / 直线距离平均
        {{ comparison.straight_line.mean_ratio?.toFixed(2) ?? '—' }}
        <template v-if="maxSnapDistance !== null">，最大映射 {{ maxSnapDistance }} m</template>
        <template v-if="comparison.component">
          ，强连通清洗剔除 {{ comparison.component.removed_nodes }} 个节点 /
          {{ comparison.component.removed_edges }} 条边
        </template>
      </p>
      <p v-if="comparison.cache_hit && comparison.matrix_build_ms" class="optimize-hint">
        首次构建矩阵 {{ comparison.matrix_build_ms.toFixed(0) }} ms，本次读取
        {{ comparison.matrix_lookup_ms.toFixed(1) }} ms。
      </p>
      <div class="export-row">
        <button type="button" @click="exportComparison">
          <Download :size="11" />对照 CSV
        </button>
        <button type="button" @click="exportPairs">
          <Download :size="11" />距离明细 CSV
        </button>
        <button type="button" @click="exportGeoJson">
          <Download :size="11" />路线 GeoJSON
        </button>
        <button type="button" @click="exportGpx">
          <Download :size="11" />路线 GPX
        </button>
        <button type="button" @click="copySummary">
          <Copy :size="11" />{{ copied ? '已复制' : '复制摘要' }}
        </button>
      </div>
    </div>

    <div class="metric-grid">
      <div class="metric-card">
        <span>总距离</span>
        <strong>{{ distance }}</strong>
      </div>
      <div class="metric-card">
        <span>{{ timeLabel }}</span>
        <strong>{{ duration }}</strong>
      </div>
      <div class="metric-card">
        <span>周边POI</span>
        <strong>{{ poiCount ?? '—' }}</strong>
      </div>
    </div>

    <div v-if="shadeResult" class="shade-summary">
      <div class="shade-summary__head">
        <span><SunMedium :size="14" /> 阴凉路线对照</span>
        <small>
          太阳高度 {{ shadeResult.solar.altitude_deg.toFixed(1) }}° ·
          方位 {{ shadeResult.solar.azimuth_deg.toFixed(0) }}°
        </small>
      </div>
      <div class="shade-summary__rows">
        <div>
          <i class="shade-dot shade-dot--base" />
          <span>原路线</span>
          <strong>{{ (shadeResult.baseline_metrics.distance_m / 1000).toFixed(2) }} km</strong>
          <small>{{ shadeResult.baseline_metrics.shade_coverage_percent.toFixed(1) }}% 阴凉</small>
        </div>
        <div>
          <i class="shade-dot shade-dot--cool" />
          <span>阴凉优先</span>
          <strong>{{ (shadeResult.shaded_metrics.distance_m / 1000).toFixed(2) }} km</strong>
          <small>{{ shadeResult.shaded_metrics.shade_coverage_percent.toFixed(1) }}% 阴凉</small>
        </div>
      </div>
      <p class="optimize-hint">
        额外绕行 {{ shadeResult.distance_delta_m >= 0 ? '+' : '' }}{{
          (shadeResult.distance_delta_m / 1000).toFixed(2)
        }} km（{{ shadeResult.distance_delta_percent >= 0 ? '+' : '' }}{{
          shadeResult.distance_delta_percent.toFixed(1)
        }}%），阴凉覆盖率提升
        {{
          (
            shadeResult.shaded_metrics.shade_coverage_percent
            - shadeResult.baseline_metrics.shade_coverage_percent
          ).toFixed(1)
        }} 个百分点。
      </p>
      <p v-if="shadeResult.warnings.length" class="shade-warning">
        {{ shadeResult.warnings[0] }}
      </p>
    </div>

    <div v-if="scheduleRows.length" class="schedule-section">
      <div class="schedule-head">
        <span>游览时刻表</span>
        <small>{{ isClosedRoute ? '闭环' : '开放' }} · 按纯通行时间与逐站停留估算</small>
      </div>
      <div class="schedule-table">
        <div class="schedule-row schedule-row--head">
          <span>站点</span>
          <span>时间</span>
          <span>停留</span>
          <span>状态</span>
        </div>
        <div
          v-for="row in scheduleRows"
          :key="row.key"
          class="schedule-row"
          :class="[`schedule-row--${row.kind}`, `schedule-state--${row.state}`]"
        >
          <span
            class="schedule-name"
            :title="row.info?.scenic_note ?? row.info?.opening_hours ?? undefined"
          >
            {{ row.name }}
            <small v-if="row.info?.opening_hours">
              {{ row.info.opening_hours }}
            </small>
          </span>
          <span>{{ scheduleTime(row) }}</span>
          <span class="schedule-stay">
            {{ scheduleStay(row) }}
            <small v-if="scheduleSuggestion(row)">
              {{ scheduleSuggestion(row) }}
            </small>
          </span>
          <span class="schedule-state">{{ row.stateText }}</span>
        </div>
      </div>
      <p class="schedule-summary">{{ scheduleSummary }}</p>
    </div>

    <ol v-if="route?.segments.length" class="segment-list">
      <li v-for="segment in route.segments" :key="segment.index">
        {{ segmentText(segment.index, segment.distance_m, segment.duration_min) }}
      </li>
    </ol>

    <p v-if="budgetText" class="optimize-hint" :class="{ 'budget-warning': budgetWarning }">
      {{ budgetText }}
    </p>
    <p v-if="routeStayText" class="optimize-hint">
      {{ routeStayText }}
    </p>

    <div v-if="closureWarnings.length" class="closure-warning">
      <strong>开放时间提示</strong>
      <p v-for="warning in closureWarnings" :key="warning.key">
        {{ warning.message }}
      </p>
      <small>提示不会阻止路线规划，可继续前往或调整日期、开始时间和停留时间。</small>
    </div>

    <div v-if="route && !comparison" class="export-row">
      <button type="button" @click="exportGeoJson">
        <Download :size="11" />路线 GeoJSON
      </button>
      <button type="button" @click="copySummary">
        <Copy :size="11" />{{ copied ? '已复制' : '复制摘要' }}
      </button>
      <button type="button" @click="exportGpx">
        <Download :size="11" />路线 GPX
      </button>
    </div>

    <div v-if="routeStops.length > 2" class="removal-section">
      <div class="removal-head">
        <span>路线地点</span>
        <small>勾选要移出本次规划的地点</small>
      </div>
      <div class="removal-list">
        <label
          v-for="(stop, index) in routeStops"
          :key="stop.key"
          class="removal-item"
          :class="{ removed: removedStopKeys.includes(stop.key) }"
        >
          <input
            type="checkbox"
            :checked="removedStopKeys.includes(stop.key)"
            @change="toggleRemoval(stop.key)"
          />
          <b>{{ index + 1 }}</b>
          <span>{{ stop.name }}</span>
          <em v-if="removedStopKeys.includes(stop.key)">移出</em>
        </label>
      </div>
      <div class="removal-actions">
        <button
          type="button"
          :disabled="props.loading
            || remainingStops.length < 2
            || (!removedCount && !hasAppliedRemoval)"
          @click="applyRemoval"
        >
          {{
            props.loading
              ? '正在重算保留地点…'
              : removedCount
                ? `仅规划保留的 ${remainingStops.length} 个地点`
                : hasAppliedRemoval
                  ? `恢复全部 ${remainingStops.length} 个地点并重规划`
                  : `仅规划保留的 ${remainingStops.length} 个地点`
          }}
        </button>
        <button v-if="removedCount" type="button" class="removal-clear" @click="clearRemoval">
          清空选择
        </button>
      </div>
      <p class="optimize-hint">
        暗色：原路线与已移出地点；亮色：当前保留路线。重合路段显示新路线。
      </p>
    </div>

    <div class="data-footnote">
      <Footprints :size="14" />
      <span>{{ dataSource || '等待规划' }}</span>
      <i />
      <span>© OSM</span>
    </div>
  </section>
</template>

<style scoped>
.planner-panel {
  position: relative;
  width: 100%;
  height: 100%;
  max-height: none;
  overflow-x: hidden;
  overflow-y: auto;
  padding: 22px;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  backdrop-filter: none;
  scrollbar-color: rgba(77, 107, 254, 0.24) transparent;
}

.panel-kicker {
  display: flex;
  align-items: center;
  gap: 9px;
  color: rgba(48, 78, 170, 0.7);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.18em;
}

.pulse-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #4d6bfe;
  box-shadow: 0 0 0 0 rgba(77, 107, 254, 0.42);
  animation: pulse 2s infinite;
}

.panel-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 15px 0 22px;
}

h1 {
  max-width: 260px;
  margin: 0;
  font-size: 25px;
  line-height: 1.15;
  letter-spacing: -0.04em;
}

.panel-title-row p {
  margin: 8px 0 0;
  color: var(--muted);
  font-size: 12px;
}

.panel-title-row h1 { color: #1d3475; }

.planner-mode {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
  margin-bottom: 16px;
  padding: 4px;
  border: 1px solid rgba(77, 107, 254, 0.12);
  border-radius: 13px;
  background: rgba(77, 107, 254, 0.05);
}

.planner-mode button {
  display: flex;
  height: 34px;
  align-items: center;
  justify-content: center;
  gap: 6px;
  color: rgba(37, 58, 111, 0.56);
  border: 0;
  border-radius: 9px;
  background: transparent;
  font-size: 10px;
  transition: 180ms ease;
}

.planner-mode button.active {
  color: #2949ad;
  background: rgba(77, 107, 254, 0.12);
  box-shadow: inset 0 0 18px rgba(77, 107, 254, 0.05);
}

.planner-fields {
  display: grid;
  gap: 12px;
}

.planner-field {
  min-width: 0;
}

.selected-location {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-top: 6px;
  padding: 5px 7px 5px 9px;
  color: rgba(28, 49, 100, 0.76);
  border-left: 2px solid #4d6bfe;
  border-radius: 6px;
  background: rgba(77, 107, 254, 0.07);
  font-size: 10px;
}

.selected-location--end {
  border-left-color: #7f9dff;
}

.selected-location span {
  overflow: hidden;
  flex: 1;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.selected-location button,
.stop-item button {
  display: grid;
  width: 22px;
  height: 22px;
  flex: 0 0 auto;
  place-items: center;
  color: rgba(35, 56, 108, 0.54);
  border: 0;
  border-radius: 6px;
  background: rgba(77, 107, 254, 0.06);
}

.selected-location button:hover,
.stop-item button:hover:not(:disabled) {
  color: #2b4ab0;
  background: rgba(77, 107, 254, 0.13);
}

.stop-list {
  display: grid;
  gap: 5px;
  margin-top: 7px;
}

.stop-list--free {
  max-height: 174px;
  overflow-y: auto;
}

.stop-item {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 5px;
  padding: 6px;
  border: 1px solid rgba(77, 107, 254, 0.1);
  border-radius: 9px;
  background: rgba(248, 250, 255, 0.72);
}

.stop-item b {
  display: grid;
  width: 20px;
  height: 20px;
  flex: 0 0 auto;
  place-items: center;
  color: #fff;
  border-radius: 7px;
  background: #607df5;
  font-size: 9px;
}

.stop-item span {
  overflow: hidden;
  flex: 1;
  color: rgba(29, 49, 98, 0.76);
  font-size: 10px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stop-item button:disabled {
  cursor: default;
  opacity: 0.18;
}

.stop-list__empty,
.free-mode-hint {
  padding: 9px 10px;
  color: rgba(38, 59, 109, 0.5);
  border: 1px dashed rgba(77, 107, 254, 0.17);
  border-radius: 10px;
  background: rgba(77, 107, 254, 0.035);
  font-size: 9px;
  line-height: 1.55;
}

.loop-option {
  display: flex;
  align-items: center;
  gap: 7px;
  color: rgba(37, 57, 107, 0.62);
  font-size: 10px;
}

.loop-option input {
  accent-color: #4d6bfe;
}

.compass-orbit {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  color: #4d6bfe;
  border: 1px solid rgba(77, 107, 254, 0.24);
  border-radius: 50%;
  background: radial-gradient(circle, rgba(77, 107, 254, 0.15), transparent 68%);
  animation: float 4s ease-in-out infinite;
}

.route-inputs {
  position: relative;
  display: grid;
  gap: 13px;
  padding-left: 27px;
}

.route-inputs label > span,
.field-label {
  display: block;
  margin: 0 0 6px 2px;
  color: rgba(38, 58, 108, 0.58);
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.route-thread {
  position: absolute;
  top: 29px;
  bottom: 18px;
  left: 5px;
  width: 10px;
}

.thread-dot {
  position: absolute;
  left: 1px;
  width: 8px;
  height: 8px;
  border: 2px solid #91ffe0;
  border-radius: 50%;
  background: #10211f;
}

.thread-dot--start { top: 0; }
.thread-dot--end {
  bottom: 0;
  border-radius: 2px;
  border-color: #ffd38b;
}

.thread-line {
  position: absolute;
  top: 13px;
  bottom: 13px;
  left: 4px;
  width: 1px;
  background: linear-gradient(#77f9d2, rgba(255, 210, 136, 0.72));
  opacity: 0.45;
}

.input-shell {
  display: flex;
  align-items: center;
  gap: 9px;
  height: 43px;
  padding: 0 12px;
  color: rgba(154, 255, 226, 0.62);
  border: 1px solid rgba(192, 255, 238, 0.1);
  border-radius: 13px;
  background: rgba(5, 17, 16, 0.47);
  transition: 180ms ease;
}

.input-shell:focus-within {
  border-color: rgba(122, 255, 215, 0.4);
  box-shadow: 0 0 0 3px rgba(71, 224, 184, 0.08);
  transform: translateY(-1px);
}

.input-shell input {
  width: 100%;
  border: 0;
  outline: 0;
  color: var(--text);
  background: transparent;
  font: inherit;
  font-size: 13px;
}

.input-shell input::placeholder { color: rgba(219, 255, 245, 0.25); }

.category-section { margin-top: 18px; }
.category-grid { display: flex; flex-wrap: wrap; gap: 7px; }

.category-chip {
  padding: 7px 11px;
  color: rgba(35, 56, 108, 0.58);
  border: 1px solid rgba(77, 107, 254, 0.12);
  border-radius: 999px;
  background: rgba(77, 107, 254, 0.045);
  font-size: 11px;
  transition: 180ms ease;
}

.category-chip:hover { transform: translateY(-1px); }
.category-chip.active {
  color: #2949ad;
  border-color: rgba(77, 107, 254, 0.34);
  background: rgba(77, 107, 254, 0.12);
  box-shadow: inset 0 0 18px rgba(77, 107, 254, 0.05);
}

.weight-section { margin-top: 14px; }

.shade-section {
  margin-top: 14px;
  padding: 10px;
  border: 1px solid rgba(77, 107, 254, 0.16);
  border-radius: 12px;
  background: rgba(77, 107, 254, 0.045);
}

.shade-section.active {
  border-color: rgba(77, 107, 254, 0.34);
  background: rgba(77, 107, 254, 0.075);
}

.shade-toggle {
  display: grid;
  width: 100%;
  grid-template-columns: auto 1fr auto;
  align-items: center;
  gap: 9px;
  padding: 0;
  color: #243d35;
  text-align: left;
  border: 0;
  background: transparent;
  font: inherit;
  cursor: pointer;
}

.shade-toggle__icon {
  display: grid;
  width: 30px;
  height: 30px;
  place-items: center;
  color: #4d6bfe;
  border-radius: 9px;
  background: rgba(77, 107, 254, 0.12);
}

.shade-toggle__copy {
  display: grid;
  gap: 2px;
}

.shade-toggle__copy strong {
  font-size: 11px;
  font-weight: 750;
}

.shade-toggle__copy small {
  color: rgba(40, 62, 54, 0.58);
  font-size: 9px;
  line-height: 1.35;
}

.shade-switch {
  position: relative;
  width: 31px;
  height: 18px;
  border: 1px solid rgba(77, 107, 254, 0.2);
  border-radius: 999px;
  background: rgba(77, 107, 254, 0.12);
  transition: 180ms ease;
}

.shade-switch i {
  position: absolute;
  top: 2px;
  left: 2px;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  background: #fff;
  box-shadow: 0 1px 4px rgba(27, 48, 39, 0.24);
  transition: 180ms ease;
}

.shade-toggle[aria-pressed='true'] .shade-switch {
  border-color: #4d6bfe;
  background: #4d6bfe;
}

.shade-toggle[aria-pressed='true'] .shade-switch i {
  transform: translateX(13px);
}

.shade-options {
  margin-top: 9px;
  padding-top: 8px;
  border-top: 1px solid rgba(77, 107, 254, 0.12);
}

.shade-options label {
  display: grid;
  grid-template-columns: 1fr auto;
  align-items: center;
  gap: 4px 8px;
  color: rgba(40, 62, 54, 0.64);
  font-size: 9px;
}

.shade-options label strong {
  color: #3558d6;
  font-size: 10px;
}

.shade-options input[type='range'] {
  width: 100%;
  grid-column: 1 / -1;
  accent-color: #4d6bfe;
}

.weight-toggle {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 5px;
  padding: 4px;
  border: 1px solid rgba(77, 107, 254, 0.12);
  border-radius: 11px;
  background: rgba(77, 107, 254, 0.045);
}

.stay-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 7px;
}

.stay-grid label {
  display: grid;
  gap: 4px;
  color: rgba(38, 58, 108, 0.58);
  font-size: 9px;
}

.stay-grid input {
  width: 100%;
  height: 32px;
  padding: 0 8px;
  color: #1f387c;
  border: 1px solid rgba(77, 107, 254, 0.14);
  border-radius: 8px;
  outline: 0;
  background: rgba(255, 255, 255, 0.76);
  font: inherit;
  font-size: 11px;
}

.stay-grid input:focus {
  border-color: rgba(77, 107, 254, 0.42);
  box-shadow: 0 0 0 3px rgba(77, 107, 254, 0.08);
}

.stay-config {
  margin-top: 9px;
  padding: 9px;
  border: 1px solid rgba(77, 107, 254, 0.12);
  border-radius: 10px;
  background: rgba(77, 107, 254, 0.035);
}

.stay-config__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: rgba(38, 58, 108, 0.62);
  font-size: 9px;
  font-weight: 700;
}

.stay-config__head button {
  padding: 0;
  color: #4160c8;
  border: 0;
  background: transparent;
  font: inherit;
  font-size: 9px;
  font-weight: 600;
  cursor: pointer;
}

.stay-config__row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 64px;
  gap: 4px 8px;
  align-items: center;
  margin-top: 7px;
}

.stay-config__name {
  overflow: hidden;
  color: #263c6b;
  font-size: 10px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stay-config__row small {
  grid-column: 1;
  grid-row: 2;
  color: rgba(40, 61, 112, 0.48);
  font-size: 8px;
}

.stay-config__row input {
  grid-column: 2;
  grid-row: 1 / span 2;
  width: 100%;
  height: 30px;
  padding: 0 7px;
  color: #1f387c;
  border: 1px solid rgba(77, 107, 254, 0.14);
  border-radius: 8px;
  outline: 0;
  background: rgba(255, 255, 255, 0.82);
  font: inherit;
  font-size: 11px;
}

.stay-config__row input:focus {
  border-color: rgba(77, 107, 254, 0.42);
  box-shadow: 0 0 0 3px rgba(77, 107, 254, 0.08);
}

.budget-warning {
  color: #b45309;
  font-weight: 600;
}

.closure-warning {
  margin-top: 9px;
  padding: 9px 10px;
  color: #8a4b08;
  border: 1px solid rgba(217, 119, 6, 0.28);
  border-radius: 10px;
  background: rgba(251, 191, 36, 0.09);
  font-size: 9px;
  line-height: 1.55;
}

.closure-warning strong {
  display: block;
  margin-bottom: 4px;
  font-size: 10px;
}

.closure-warning p {
  margin: 2px 0;
}

.closure-warning small {
  display: block;
  margin-top: 5px;
  color: rgba(138, 75, 8, 0.72);
  font-size: 8px;
}

.schedule-section {
  margin-top: 12px;
  padding: 10px;
  border: 1px solid rgba(77, 107, 254, 0.12);
  border-radius: 12px;
  background: rgba(77, 107, 254, 0.035);
}

.schedule-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 7px;
}

.schedule-head span {
  color: #1f387c;
  font-size: 11px;
  font-weight: 700;
}

.schedule-head small {
  color: rgba(40, 61, 112, 0.46);
  font-size: 8px;
}

.schedule-table {
  display: grid;
  gap: 4px;
}

.schedule-row {
  display: grid;
  grid-template-columns: minmax(78px, 1.4fr) 1.25fr 0.62fr 0.82fr;
  align-items: center;
  gap: 6px;
  min-height: 32px;
  padding: 5px 7px;
  color: rgba(31, 56, 124, 0.78);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.58);
  font-size: 9px;
  line-height: 1.35;
}

.schedule-row--head {
  min-height: 0;
  padding: 0 7px;
  color: rgba(38, 58, 108, 0.44);
  background: transparent;
  font-size: 8px;
  font-weight: 700;
  letter-spacing: 0.04em;
}

.schedule-row--start {
  background: rgba(77, 107, 254, 0.07);
}

.schedule-row--return {
  color: rgba(40, 61, 112, 0.58);
  background: transparent;
}

.schedule-name {
  display: flex;
  min-width: 0;
  flex-direction: column;
  color: #1f387c;
  font-weight: 650;
}

.schedule-name small {
  overflow: hidden;
  color: rgba(40, 61, 112, 0.44);
  font-size: 7.5px;
  font-weight: 400;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.schedule-stay {
  display: flex;
  min-width: 0;
  flex-direction: column;
  color: rgba(31, 56, 124, 0.78);
}

.schedule-stay small {
  color: rgba(40, 61, 112, 0.42);
  font-size: 7px;
  white-space: nowrap;
}

.schedule-state {
  justify-self: start;
  padding: 2px 5px;
  border-radius: 999px;
  background: rgba(77, 107, 254, 0.08);
  color: rgba(40, 61, 112, 0.7);
  font-size: 8px;
  font-weight: 700;
  white-space: nowrap;
}

.schedule-state--open .schedule-state {
  color: #1d6b4f;
  background: rgba(34, 160, 110, 0.12);
}

.schedule-state--before-open .schedule-state,
.schedule-state--over-close .schedule-state {
  color: #9a5b06;
  background: rgba(217, 119, 6, 0.13);
}

.schedule-state--closed .schedule-state,
.schedule-state--weekday-closed .schedule-state {
  color: #a33a2c;
  background: rgba(220, 77, 58, 0.12);
}

.schedule-state--return .schedule-state {
  color: rgba(40, 61, 112, 0.55);
  background: rgba(77, 107, 254, 0.06);
}

.schedule-summary {
  margin: 7px 0 0;
  color: rgba(40, 61, 112, 0.56);
  font-size: 8.5px;
}

.weight-toggle button {
  height: 30px;
  color: rgba(37, 58, 111, 0.56);
  border: 0;
  border-radius: 8px;
  background: transparent;
  font-size: 10px;
  font-weight: 650;
  transition: 180ms ease;
}

.weight-toggle button.active {
  color: #2949ad;
  background: rgba(77, 107, 254, 0.14);
  box-shadow: inset 0 0 16px rgba(77, 107, 254, 0.05);
}

.weight-toggle--three {
  grid-template-columns: repeat(3, 1fr);
}

.export-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}

.export-row button {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 6px 9px;
  color: rgba(35, 56, 108, 0.62);
  border: 1px solid rgba(77, 107, 254, 0.14);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.5);
  font-size: 9px;
}

.export-row button:hover {
  color: #2949ad;
  border-color: rgba(77, 107, 254, 0.32);
  background: rgba(77, 107, 254, 0.08);
}

.plan-button {
  position: relative;
  display: flex;
  overflow: hidden;
  width: 100%;
  height: 47px;
  align-items: center;
  justify-content: center;
  gap: 9px;
  margin-top: 19px;
  color: #fff;
  border: 0;
  border-radius: 14px;
  background: linear-gradient(105deg, #3f5ee9, #6683ff 52%, #9db3ff);
  box-shadow: 0 12px 32px rgba(77, 107, 254, 0.24);
  font-weight: 750;
  transition: 200ms ease;
}

.plan-button:hover:not(:disabled) {
  transform: translateY(-2px);
  box-shadow: 0 16px 38px rgba(77, 107, 254, 0.34);
}

.plan-button:disabled { cursor: progress; opacity: 0.82; }

.optimize-button {
  display: flex;
  width: 100%;
  height: 40px;
  align-items: center;
  justify-content: center;
  gap: 8px;
  margin-top: 8px;
  color: #2949ad;
  border: 1px solid rgba(77, 107, 254, 0.28);
  border-radius: 12px;
  background: rgba(77, 107, 254, 0.06);
  font-size: 13px;
  font-weight: 700;
}

.optimize-button:disabled { cursor: not-allowed; opacity: 0.55; }

.optimize-hint {
  margin: 8px 2px 0;
  color: rgba(38, 58, 108, 0.5);
  font-size: 10px;
  line-height: 1.5;
}

.comparison {
  display: grid;
  gap: 6px;
  margin-top: 12px;
}

.comparison-head,
.comparison-row {
  display: grid;
  grid-template-columns: 1.3fr 0.7fr 0.7fr 0.8fr;
  gap: 4px 8px;
  align-items: center;
}

.comparison-head {
  color: rgba(38, 58, 108, 0.48);
  font-size: 9px;
  letter-spacing: 0.06em;
}

.comparison-row {
  padding: 8px;
  border: 1px solid rgba(77, 107, 254, 0.12);
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.45);
  text-align: left;
}

.comparison-row strong,
.comparison-row span {
  color: #1f387c;
  font-size: 11px;
}

.comparison-row small {
  grid-column: 1 / -1;
  color: rgba(38, 58, 108, 0.62);
  font-size: 10px;
  line-height: 1.45;
}

.comparison-row.active {
  border-color: rgba(77, 107, 254, 0.45);
  background: rgba(77, 107, 254, 0.1);
}

.segment-list {
  display: grid;
  gap: 4px;
  margin: 10px 0 0;
  padding: 0;
  list-style: none;
}

.segment-list li {
  color: rgba(31, 56, 124, 0.78);
  font-size: 11px;
}

.spinner--blue {
  border-color: rgba(41, 73, 173, 0.25);
  border-top-color: #2949ad;
}
.button-shine {
  position: absolute;
  top: -50%;
  left: -35%;
  width: 28%;
  height: 200%;
  background: rgba(255, 255, 255, 0.36);
  transform: skewX(-22deg);
  animation: shine 4.5s ease-in-out infinite;
}

.spinner {
  width: 15px;
  height: 15px;
  border: 2px solid rgba(255, 255, 255, 0.35);
  border-top-color: #fff;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
  margin-top: 13px;
}

.shade-summary {
  margin-top: 12px;
  padding: 11px;
  border: 1px solid rgba(38, 139, 104, 0.2);
  border-radius: 12px;
  background: linear-gradient(135deg, rgba(38, 139, 104, 0.07), rgba(255, 255, 255, 0.52));
}

.shade-summary__head,
.shade-summary__rows > div {
  display: flex;
  align-items: center;
  gap: 7px;
}

.shade-summary__head {
  justify-content: space-between;
  color: #1f6d54;
  font-size: 10px;
  font-weight: 750;
}

.shade-summary__head span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.shade-summary__head small {
  color: rgba(41, 71, 60, 0.54);
  font-size: 8px;
  font-weight: 500;
}

.shade-summary__rows {
  display: grid;
  gap: 5px;
  margin-top: 8px;
}

.shade-summary__rows > div {
  display: grid;
  grid-template-columns: 7px 1fr auto auto;
  padding: 6px 7px;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.5);
  font-size: 9px;
}

.shade-summary__rows strong {
  color: #243d35;
  font-size: 10px;
}

.shade-summary__rows small {
  color: rgba(39, 65, 55, 0.56);
}

.shade-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.shade-dot--base { background: #d6933e; }
.shade-dot--cool { background: #268b68; }

.shade-warning {
  margin: 7px 0 0;
  color: #925f27;
  font-size: 8px;
  line-height: 1.45;
}

.metric-card {
  padding: 10px;
  border: 1px solid rgba(77, 107, 254, 0.1);
  border-radius: 12px;
  background: rgba(77, 107, 254, 0.045);
}

.metric-card span {
  display: block;
  color: rgba(38, 58, 108, 0.48);
  font-size: 9px;
}

.metric-card strong {
  display: block;
  margin-top: 3px;
  color: #1f387c;
  font-size: 14px;
}

.removal-section {
  margin-top: 14px;
  padding: 10px;
  border: 1px solid rgba(77, 107, 254, 0.12);
  border-radius: 12px;
  background: rgba(77, 107, 254, 0.035);
}

.removal-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 7px;
}

.removal-head span {
  color: #1f387c;
  font-size: 11px;
  font-weight: 700;
}

.removal-head small {
  color: rgba(38, 58, 108, 0.48);
  font-size: 9px;
}

.removal-list {
  display: grid;
  max-height: 164px;
  gap: 4px;
  overflow-y: auto;
}

.removal-item {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 6px;
  padding: 5px 7px;
  border: 1px solid rgba(77, 107, 254, 0.1);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.48);
  transition: 160ms ease;
}

.removal-item.removed {
  border-color: rgba(120, 130, 155, 0.24);
  background: rgba(120, 130, 155, 0.1);
  opacity: 0.72;
}

.removal-item input {
  flex: 0 0 auto;
  accent-color: #4d6bfe;
}

.removal-item b {
  display: grid;
  width: 18px;
  height: 18px;
  flex: 0 0 auto;
  place-items: center;
  color: #fff;
  border-radius: 6px;
  background: #607df5;
  font-size: 8px;
}

.removal-item.removed b {
  background: #8690a8;
}

.removal-item span {
  overflow: hidden;
  flex: 1;
  color: rgba(29, 49, 98, 0.78);
  font-size: 10px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.removal-item em {
  color: #7c879e;
  font-size: 8px;
  font-style: normal;
}

.removal-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}

.removal-actions button {
  padding: 7px 10px;
  color: #fff;
  border: 0;
  border-radius: 8px;
  background: linear-gradient(105deg, #3f5ee9, #6683ff);
  font-size: 9px;
  font-weight: 650;
}

.removal-actions button:disabled {
  cursor: not-allowed;
  opacity: 0.42;
}

.removal-actions .removal-clear {
  color: rgba(35, 56, 108, 0.62);
  border: 1px solid rgba(77, 107, 254, 0.14);
  background: rgba(255, 255, 255, 0.5);
  font-weight: 500;
}

.data-footnote {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-top: 13px;
  color: rgba(38, 58, 108, 0.44);
  font-size: 9px;
  letter-spacing: 0.05em;
  text-transform: uppercase;
}

.data-footnote i {
  width: 3px;
  height: 3px;
  border-radius: 50%;
  background: currentColor;
}

@keyframes pulse {
  70% { box-shadow: 0 0 0 7px rgba(77, 107, 254, 0); }
  100% { box-shadow: 0 0 0 0 rgba(77, 107, 254, 0); }
}
@keyframes float { 50% { transform: translateY(-4px) rotate(8deg); } }
@keyframes shine {
  0%, 70% { left: -35%; opacity: 0; }
  78% { opacity: 1; }
  100% { left: 120%; opacity: 0; }
}
@keyframes spin { to { transform: rotate(360deg); } }

@media (max-width: 900px) {
  .planner-panel {
    width: 100%;
  }
}
</style>
