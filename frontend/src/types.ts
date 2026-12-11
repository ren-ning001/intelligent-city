export interface Coordinate {
  latitude: number
  longitude: number
}

export type NetworkType = 'walk' | 'bike' | 'drive'
export type WeightKind = 'length' | 'time'
export type CostUnit = 'm' | 's'

export interface HealthStatus {
  status: string
  service: string
  deepseek_configured: boolean
  dsh_profile: string
  dsh_model: string
  dsh_session_root: string
  dsh_session_files: number
  zyourroad_conversation_files: number
  zyourroad_event_files: number
  supported_categories: string[]
  data_ready?: boolean
  data_warnings?: string[]
  demo_cache?: {
    ready: boolean
    status: string
    detail: string
    manifest?: string
    files?: Array<{
      name?: string
      label: string
      path: string
      status: string
      detail: string
      size_bytes: number
    }>
  }
  agent_ready?: boolean
  agent_checks?: {
    ready: boolean
    deepseek_configured: boolean
    dsh_patch_present: boolean
    session_dir_writable: boolean
    sdk_importable: boolean
    issues: string[]
  }
  offline_regions: Array<{
    id: string
    name: string
    available: boolean
    status?: string
    detail?: string
    size_bytes?: number
  }>
}

export interface GeocodeResult extends Coordinate {
  query: string
  display_name: string
  suggested_stay_minutes?: number | null
  opening_hours?: string | null
  scenic_area?: string | null
  scenic_note?: string | null
}

export interface LocationSearchResult {
  query: string
  results: GeocodeResult[]
}

export interface PoiFeature {
  osm_type: string
  osm_id: string
  name: string
  categories: Record<string, boolean>
  latitude: number
  longitude: number
  suggested_stay_minutes?: number | null
  opening_hours?: string | null
  scenic_area?: string | null
  scenic_note?: string | null
}

export interface PoiSearchResult {
  center: Coordinate
  radius_m: number
  source: 'demo-cache' | 'offline-region' | 'query-cache' | 'openstreetmap'
  total: number
  pois: PoiFeature[]
  attribution: string
}

export interface RouteSegment {
  index: number
  distance_m: number
  duration_min?: number
  from: Coordinate
  to: Coordinate
}

export interface RouteResult {
  distance_m: number
  estimated_duration_min: number
  stay_minutes_per_stop?: number
  stay_minutes_by_stop?: number[]
  total_stay_minutes?: number
  total_duration_min?: number | null
  max_duration_min?: number | null
  within_budget?: boolean | null
  over_budget_min?: number
  network_type: NetworkType
  weight: WeightKind
  closed_loop: boolean
  speed_profile: string
  visited_points: Coordinate[]
  geometry:
    | {
        type: 'LineString'
        coordinates: [number, number][]
      }
    | {
        type: 'MultiLineString'
        coordinates: [number, number][][]
      }
  segments: RouteSegment[]
  transfers: Array<{
    start: Coordinate
    end: Coordinate
    kind: 'unrouted-transfer'
  }>
  attribution: string
}

export interface ChatMessage {
  id: string
  role: 'agent' | 'user' | 'system'
  content: string
  pending?: boolean
}

export interface AgentTrace {
  id: string
  tool: string
  title: string
  detail: string
  status: 'running' | 'completed' | 'failed'
}

export interface ConversationSummary {
  session_id: string
  title: string
  message_count: number
  updated_at: string
}

export interface ConversationHistory {
  session_id: string
  messages: Array<{
    id: string
    role: 'user' | 'agent' | 'system'
    content: string
    created_at: string
  }>
  traces: AgentTrace[]
  route?: RouteResult | null
  route_stops?: GeocodeResult[] | null
  poi_result?: PoiSearchResult | null
}

export interface ChatResponse {
  session_id: string
  answer: string
  finish_reason?: string | null
  route?: RouteResult | null
  route_stops?: GeocodeResult[] | null
  poi_result?: PoiSearchResult | null
}

export type AlgorithmName =
  | 'given_order'
  | 'nearest_neighbor'
  | 'nearest_neighbor_2opt'
  | 'held_karp'

export interface OrderAlgorithmResult {
  algorithm: AlgorithmName
  label: string
  order: number[]
  names: string[]
  cost: number
  cost_unit: CostUnit
  cost_m: number
  cost_s: number
  stay_minutes?: number
  total_duration_min?: number | null
  within_budget?: boolean | null
  over_budget_min?: number
  elapsed_ms: number
  gap_percent: number | null
  improvement_percent: number | null
  route: RouteResult
}

export interface PairRecord {
  from_index: number
  to_index: number
  from_name: string
  to_name: string
  network_m: number | null
  travel_s: number | null
  straight_m: number
  ratio: number | null
}

export interface ComponentStats {
  method: string
  nodes_before: number
  nodes_after: number
  edges_before: number
  edges_after: number
  removed_nodes: number
  removed_edges: number
  strongly_connected: boolean
}

export interface UnreachablePair {
  from_index: number
  to_index: number
  from_name: string
  to_name: string
}

export interface RouteContextStop {
  index: number
  name: string
  latitude: number
  stay_minutes?: number
  longitude: number
}

export interface RouteContextSegment {
  index: number
  distance_m: number
  duration_min: number
}

export interface RouteContext {
  distance_m: number
  estimated_duration_min: number
  stay_minutes_by_stop?: number[]
  stay_minutes_per_stop?: number
  total_duration_min?: number | null
  max_duration_min?: number | null
  within_budget?: boolean | null
  network_type: NetworkType
  weight: WeightKind
  closed_loop: boolean
  source: string
  stops: RouteContextStop[]
  segments: RouteContextSegment[]
}

export interface OptimizeResult {
  matrix_key: string
  network_cache_key: string
  preferred_algorithm: AlgorithmName
  weight: WeightKind
  closed_loop: boolean
  network_type: NetworkType
  stay_minutes_by_stop?: number[]
  stay_minutes_per_stop?: number
  total_stay_minutes?: number
  max_duration_min?: number | null
  within_budget?: boolean | null
  over_budget_min?: number
  cache_hit: boolean
  matrix_elapsed_ms: number
  matrix_build_ms: number
  matrix_lookup_ms: number
  pairs: PairRecord[]
  unreachable: UnreachablePair[]
  component: ComponentStats | null
  snap: Array<{
    index: number
    role: 'start' | 'attraction'
    name: string
    latitude: number
    longitude: number
    node_id: number
    snap_distance_m: number
  }>
  straight_line: {
    pair_count: number
    mean_ratio: number | null
    min_ratio: number | null
    max_ratio: number | null
  }
  algorithms: OrderAlgorithmResult[]
}

export interface ShadeRouteMetrics {
  distance_m: number
  duration_min: number
  shade_coverage_percent: number
  shaded_distance_m: number
  sunlit_distance_m: number
}

export interface ShadePlanResult {
  baseline_route: RouteResult
  shaded_route: RouteResult
  shade_areas: {
    type: 'FeatureCollection'
    features: Array<{
      type: 'Feature'
      properties: {
        kind: string
        height_m?: number
      }
      geometry: {
        type: 'Polygon' | 'MultiPolygon'
        coordinates: number[][][] | number[][][][]
      }
    }>
  }
  solar: {
    local_datetime: string
    timezone: string
    altitude_deg: number
    azimuth_deg: number
    is_daylight: boolean
  }
  baseline_metrics: ShadeRouteMetrics
  shaded_metrics: ShadeRouteMetrics
  distance_delta_m: number
  distance_delta_percent: number
  duration_delta_min: number
  max_detour_percent: number
  selected_penalty: number
  building_count: number
  shade_polygon_count: number
  source: 'demo-cache' | 'offline-pbf' | 'openstreetmap' | 'cache'
  warnings: string[]
  attribution: string
}
