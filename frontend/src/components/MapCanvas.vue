<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import 'maplibre-gl/dist/maplibre-gl.css'
import {
  GeoJSONSource,
  LngLatBounds,
  Map,
  Marker,
  NavigationControl,
} from 'maplibre-gl'
import type { PoiFeature, RouteResult, ShadePlanResult } from '../types'

const props = defineProps<{
  route: RouteResult | null
  baselineRoute?: RouteResult | null
  shadeAreas?: ShadePlanResult['shade_areas'] | null
  priorRoutes?: RouteResult[]
  pois: PoiFeature[]
}>()

const emit = defineEmits<{
  selectPoi: [poi: PoiFeature]
}>()

const container = ref<HTMLDivElement>()
let map: Map | null = null
let loaded = false
let endpointMarkers: Marker[] = []
let priorMarkers: Marker[] = []
let shadeMarkers: Marker[] = []

const emptyCollection = {
  type: 'FeatureCollection' as const,
  features: [],
}

function poiGeoJson() {
  return {
    type: 'FeatureCollection' as const,
    features: props.pois.map((poi) => ({
      type: 'Feature' as const,
      geometry: {
        type: 'Point' as const,
        coordinates: [poi.longitude, poi.latitude],
      },
      properties: {
        osm_id: poi.osm_id,
        name: poi.name,
      },
    })),
  }
}

function updatePois() {
  if (!map || !loaded) return
  const source = map.getSource('pois') as GeoJSONSource | undefined
  source?.setData(poiGeoJson())
}

function clearMarkers() {
  endpointMarkers.forEach((marker) => marker.remove())
  endpointMarkers = []
  priorMarkers.forEach((marker) => marker.remove())
  priorMarkers = []
}

function clearShadeMarkers() {
  shadeMarkers.forEach((marker) => marker.remove())
  shadeMarkers = []
}

function markerElement(
  kind: 'start' | 'waypoint' | 'end' | 'prior',
  label: string,
) {
  const element = document.createElement('div')
  element.className = `route-marker route-marker--${kind}`
  const badge = document.createElement('span')
  badge.textContent = label
  element.append(badge)
  return element
}

function routeLines(route: RouteResult | null = props.route): [number, number][][] {
  if (!route) return []
  return route.geometry.type === 'MultiLineString'
    ? route.geometry.coordinates
    : [route.geometry.coordinates]
}

function priorRouteGeoJson() {
  return {
    type: 'FeatureCollection' as const,
    features: (props.priorRoutes ?? []).map((route) => ({
      type: 'Feature' as const,
      properties: { kind: 'prior' },
      geometry: route.geometry,
    })),
  }
}

function priorTransferGeoJson() {
  return {
    type: 'FeatureCollection' as const,
    features: (props.priorRoutes ?? []).flatMap((route) =>
      (route.transfers ?? []).map((transfer) => ({
        type: 'Feature' as const,
        properties: { kind: transfer.kind },
        geometry: {
          type: 'LineString' as const,
          coordinates: [
            [transfer.start.longitude, transfer.start.latitude],
            [transfer.end.longitude, transfer.end.latitude],
          ],
        },
      })),
    ),
  }
}

function transferGeoJson() {
  return {
    type: 'FeatureCollection' as const,
    features: (props.route?.transfers ?? []).map((transfer) => ({
      type: 'Feature' as const,
      properties: { kind: transfer.kind },
      geometry: {
        type: 'LineString' as const,
        coordinates: [
          [transfer.start.longitude, transfer.start.latitude],
          [transfer.end.longitude, transfer.end.latitude],
        ],
      },
    })),
  }
}

function baselineRouteGeoJson() {
  if (!props.baselineRoute) return emptyCollection
  return {
    type: 'Feature' as const,
    properties: { kind: 'baseline' },
    geometry: props.baselineRoute.geometry,
  }
}

function shadeAreaGeoJson() {
  return props.shadeAreas ?? emptyCollection
}

function shadeFeatureCenter(
  feature: ShadePlanResult['shade_areas']['features'][number],
): [number, number] | null {
  const polygons: number[][][][] = feature.geometry.type === 'MultiPolygon'
    ? feature.geometry.coordinates as number[][][][]
    : [feature.geometry.coordinates as number[][][]]
  const outer = polygons.find((polygon) => polygon[0]?.length)?.[0]
  if (!outer?.length) return null
  const totals = outer.reduce<[number, number]>(
    (result, coordinate: number[]) => [
      result[0] + Number(coordinate[0]),
      result[1] + Number(coordinate[1]),
    ],
    [0, 0],
  )
  return [totals[0] / outer.length, totals[1] / outer.length]
}

function fitRouteLines(lines: [number, number][][]) {
  if (!map) return
  const coordinates = lines.flat()
  if (!coordinates.length) return
  const bounds = coordinates.reduce(
    (result, coordinate) => result.extend(coordinate),
    new LngLatBounds(coordinates[0], coordinates[0]),
  )
  map.fitBounds(bounds, {
    padding: { top: 110, right: 110, bottom: 110, left: 110 },
    duration: 1200,
    maxZoom: 16,
  })
}

function updateRoute() {
  if (!map || !loaded) return
  const source = map.getSource('route') as GeoJSONSource | undefined
  const transferSource = map.getSource('transfers') as GeoJSONSource | undefined
  const priorSource = map.getSource('prior-route') as GeoJSONSource | undefined
  const priorTransferSource = map.getSource('prior-transfers') as GeoJSONSource | undefined
  clearMarkers()

  priorSource?.setData(priorRouteGeoJson())
  priorTransferSource?.setData(priorTransferGeoJson())
  priorMarkers = (props.priorRoutes ?? []).flatMap((prior) =>
    prior.visited_points.map((point) =>
      new Marker({
        element: markerElement('prior', ''),
        anchor: 'center',
      })
        .setLngLat([point.longitude, point.latitude])
        .addTo(map!),
    ),
  )

  const lines = routeLines(props.route).filter((line) => line.length)
  const priorLines = (props.priorRoutes ?? [])
    .flatMap((prior) => routeLines(prior))
    .filter((line) => line.length)
  if (!props.route || !lines.length) {
    source?.setData(emptyCollection)
    transferSource?.setData(emptyCollection)
    fitRouteLines(priorLines)
    return
  }

  source?.setData({
    type: 'Feature',
    properties: {},
    geometry: props.route.geometry,
  })
  transferSource?.setData(transferGeoJson())

  endpointMarkers = props.route.visited_points.map((point, index, points) => {
    const kind = index === 0
      ? 'start'
      : index === points.length - 1 && !props.route?.closed_loop
        ? 'end'
        : 'waypoint'
    return new Marker({
      element: markerElement(kind, String(index + 1)),
      anchor: 'center',
    })
      .setLngLat([point.longitude, point.latitude])
      .addTo(map!)
  })

  fitRouteLines([...priorLines, ...lines])
}

function updateShadeLayers() {
  if (!map || !loaded) return
  const shadeSource = map.getSource('shade-areas') as GeoJSONSource | undefined
  const baselineSource = map.getSource('shade-baseline') as GeoJSONSource | undefined
  const shadeRouteSource = map.getSource('shade-route') as GeoJSONSource | undefined
  const comparisonVisible = Boolean(
    props.baselineRoute
    && props.route
    && props.shadeAreas,
  )
  clearShadeMarkers()

  shadeSource?.setData(shadeAreaGeoJson())
  baselineSource?.setData(baselineRouteGeoJson())
  shadeRouteSource?.setData(
    props.route
      ? {
          type: 'Feature',
          properties: { kind: 'shade' },
          geometry: props.route.geometry,
        }
      : emptyCollection,
  )

  if (map.getLayer('route-glow')) {
    map.setLayoutProperty(
      'route-glow',
      'visibility',
      comparisonVisible ? 'none' : 'visible',
    )
  }
  if (map.getLayer('route-line')) {
    map.setLayoutProperty(
      'route-line',
      'visibility',
      comparisonVisible ? 'none' : 'visible',
    )
  }
  if (comparisonVisible) {
    shadeMarkers = (props.shadeAreas?.features ?? [])
      .slice(0, 24)
      .flatMap((feature) => {
        const center = shadeFeatureCenter(feature)
        if (!center) return []
        const element = document.createElement('div')
        element.className = 'shade-area-marker'
        element.title = '建筑阴影覆盖区域'
        element.textContent = '☂'
        return [
          new Marker({ element, anchor: 'center' })
            .setLngLat(center)
            .addTo(map!),
        ]
      })
    const lines = [
      ...routeLines(props.route),
      ...routeLines(props.baselineRoute),
    ].filter((line) => line.length)
    fitRouteLines(lines)
  }
}

onMounted(() => {
  if (!container.value) return
  map = new Map({
    container: container.value,
    center: [120.1552, 30.2525],
    zoom: 13.2,
    pitch: 46,
    bearing: -12,
    attributionControl: false,
    style: {
      version: 8,
      sources: {
        osm: {
          type: 'raster',
          tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],
          tileSize: 256,
          attribution: '© OpenStreetMap contributors',
        },
      },
      layers: [
        {
          id: 'osm',
          type: 'raster',
          source: 'osm',
          paint: {
            'raster-saturation': -0.82,
            'raster-contrast': 0.08,
            'raster-brightness-min': 0.42,
            'raster-brightness-max': 0.94,
            'raster-hue-rotate': 8,
          },
        },
      ],
    },
  })
  map.addControl(new NavigationControl({ visualizePitch: true }), 'bottom-left')

  map.on('load', () => {
    if (!map) return
    loaded = true
    map.addSource('pois', { type: 'geojson', data: poiGeoJson() })
    map.addSource('shade-areas', {
      type: 'geojson',
      data: shadeAreaGeoJson(),
    })
    map.addLayer(
      {
        id: 'shade-area-fill',
        type: 'fill',
        source: 'shade-areas',
        paint: {
          'fill-color': '#58759a',
          'fill-opacity': 0.34,
        },
      },
      'poi-halo',
    )
    map.addLayer(
      {
        id: 'shade-area-edge',
        type: 'line',
        source: 'shade-areas',
        paint: {
          'line-color': '#2f4f75',
          'line-width': 1.3,
          'line-opacity': 0.78,
        },
      },
      'poi-halo',
    )
    map.addLayer({
      id: 'poi-halo',
      type: 'circle',
      source: 'pois',
      paint: {
        'circle-radius': 11,
        'circle-color': '#4d6bfe',
        'circle-opacity': 0.12,
        'circle-blur': 0.45,
      },
    })
    map.addLayer({
      id: 'poi-point',
      type: 'circle',
      source: 'pois',
      paint: {
        'circle-radius': 4.5,
        'circle-color': '#f7f9ff',
        'circle-stroke-color': '#3858d4',
        'circle-stroke-width': 1.5,
      },
    })
    map.addSource('prior-route', { type: 'geojson', data: emptyCollection })
    map.addSource('prior-transfers', { type: 'geojson', data: emptyCollection })
    map.addSource('shade-baseline', { type: 'geojson', data: emptyCollection })
    map.addSource('shade-route', { type: 'geojson', data: emptyCollection })
    map.addLayer({
      id: 'prior-transfer',
      type: 'line',
      source: 'prior-transfers',
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: {
        'line-color': '#8d8069',
        'line-width': 2,
        'line-opacity': 0.45,
        'line-dasharray': [2, 2],
      },
    })
    map.addLayer({
      id: 'prior-route-line',
      type: 'line',
      source: 'prior-route',
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: {
        'line-color': '#5f6b85',
        'line-width': 4,
        'line-opacity': 0.78,
      },
    })
    map.addLayer({
      id: 'shade-baseline-line',
      type: 'line',
      source: 'shade-baseline',
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: {
        'line-color': '#d6933e',
        'line-width': 5.2,
        'line-opacity': 0.9,
        'line-dasharray': [2.2, 2],
      },
    })
    map.addLayer({
      id: 'shade-route-glow',
      type: 'line',
      source: 'shade-route',
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: {
        'line-color': '#268b68',
        'line-width': 11,
        'line-opacity': 0.15,
        'line-blur': 6,
      },
    })
    map.addLayer({
      id: 'shade-route-line',
      type: 'line',
      source: 'shade-route',
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: {
        'line-color': '#1f8061',
        'line-width': 3.6,
        'line-opacity': 0.96,
      },
    })
    map.addSource('route', { type: 'geojson', data: emptyCollection })
    map.addSource('transfers', { type: 'geojson', data: emptyCollection })
    map.addLayer({
      id: 'route-transfer',
      type: 'line',
      source: 'transfers',
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: {
        'line-color': '#e29a39',
        'line-width': 3,
        'line-opacity': 0.9,
        'line-dasharray': [2, 2],
      },
    })
    map.addLayer({
      id: 'route-glow',
      type: 'line',
      source: 'route',
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: {
        'line-color': '#4d6bfe',
        'line-width': 13,
        'line-opacity': 0.17,
        'line-blur': 7,
      },
    })
    map.addLayer({
      id: 'route-line',
      type: 'line',
      source: 'route',
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: {
        'line-color': '#4264ed',
        'line-width': 4,
        'line-opacity': 0.95,
      },
    })
    updateRoute()
    updateShadeLayers()
  })

  map.on('click', 'poi-point', (event) => {
    const osmId = event.features?.[0]?.properties?.osm_id
    const poi = props.pois.find((item) => item.osm_id === String(osmId))
    if (poi) emit('selectPoi', poi)
  })
  map.on('mouseenter', 'poi-point', () => {
    if (map) map.getCanvas().style.cursor = 'pointer'
  })
  map.on('mouseleave', 'poi-point', () => {
    if (map) map.getCanvas().style.cursor = ''
  })
})

watch(() => props.pois, updatePois, { deep: true })
watch(() => props.route, updateRoute, { deep: true })
watch(() => props.priorRoutes, updateRoute, { deep: true })
watch(
  () => [props.route, props.baselineRoute, props.shadeAreas],
  updateShadeLayers,
  { deep: true },
)

onBeforeUnmount(() => {
  clearMarkers()
  clearShadeMarkers()
  map?.remove()
  map = null
})
</script>

<template>
  <div ref="container" class="map-canvas" />
  <div v-if="baselineRoute && shadeAreas" class="shade-map-legend">
    <strong>日照阴凉对照</strong>
    <span><i class="legend-line legend-line--base" />原最短路线</span>
    <span><i class="legend-line legend-line--shade" />阴凉优先路线</span>
    <span><i class="legend-area" />建筑阴影面积</span>
  </div>
</template>

<style scoped>
.map-canvas {
  position: absolute;
  inset: 0;
  background: #eaf0ff;
}

.shade-map-legend {
  position: absolute;
  right: 24px;
  bottom: 26px;
  z-index: 3;
  display: grid;
  gap: 5px;
  min-width: 148px;
  padding: 10px 12px;
  color: #33443d;
  border: 1px solid rgba(46, 79, 66, 0.18);
  border-radius: 10px;
  background: rgba(249, 250, 247, 0.9);
  box-shadow: 0 12px 30px rgba(28, 52, 42, 0.12);
  backdrop-filter: blur(14px);
  font-size: 9px;
}

.shade-map-legend strong {
  margin-bottom: 2px;
  color: #1f342b;
  font-size: 10px;
}

.shade-map-legend span {
  display: flex;
  align-items: center;
  gap: 7px;
}

.legend-line {
  display: inline-block;
  width: 20px;
  height: 0;
  border-top: 3px solid;
}

.legend-line--base {
  border-color: #d6933e;
  border-top-style: dashed;
}

.legend-line--shade {
  border-color: #1f8061;
}

.legend-area {
  display: inline-block;
  width: 20px;
  height: 9px;
  border: 1px solid rgba(47, 79, 117, 0.62);
  background: rgba(88, 117, 154, 0.36);
}

:global(.shade-area-marker) {
  display: grid;
  width: 17px;
  height: 17px;
  place-items: center;
  color: #fff;
  border: 1px solid rgba(232, 239, 255, 0.9);
  border-radius: 50%;
  background: rgba(77, 107, 254, 0.9);
  box-shadow: 0 2px 7px rgba(41, 67, 157, 0.3);
  font-size: 9px;
  line-height: 1;
}

:global(.maplibregl-ctrl-bottom-left) {
  left: 22px;
  bottom: 24px;
}

:global(.maplibregl-ctrl-group) {
  overflow: hidden;
  border: 1px solid rgba(77, 107, 254, 0.2);
  border-radius: 13px;
  background: rgba(248, 250, 255, 0.88);
  box-shadow: 0 12px 36px rgba(27, 52, 117, 0.2);
  backdrop-filter: blur(18px);
}

:global(.maplibregl-ctrl button) {
  filter: opacity(0.68);
}

:global(.route-marker) {
  display: grid;
  width: 28px;
  height: 28px;
  place-items: center;
  border-radius: 50%;
  background: rgba(248, 250, 255, 0.94);
  border: 1px solid rgba(77, 107, 254, 0.72);
  box-shadow: 0 0 0 7px rgba(77, 107, 254, 0.12), 0 0 30px rgba(77, 107, 254, 0.42);
}

:global(.route-marker span) {
  display: grid;
  width: 18px;
  height: 18px;
  place-items: center;
  color: #fff;
  border-radius: 50%;
  background: #4d6bfe;
  font-size: 9px;
  font-weight: 800;
}

:global(.route-marker--waypoint) {
  width: 24px;
  height: 24px;
  border-color: rgba(105, 133, 236, 0.72);
  box-shadow: 0 0 0 5px rgba(77, 107, 254, 0.09), 0 0 22px rgba(77, 107, 254, 0.3);
}

:global(.route-marker--waypoint span) {
  width: 15px;
  height: 15px;
  font-size: 8px;
}

:global(.route-marker--end) {
  border-radius: 8px;
  transform: rotate(12deg);
  border-color: rgba(45, 72, 177, 0.82);
  box-shadow: 0 0 0 7px rgba(77, 107, 254, 0.11), 0 0 30px rgba(45, 72, 177, 0.38);
}

:global(.route-marker--end span) {
  border-radius: 2px;
  background: #2947b8;
  transform: rotate(-12deg);
}

:global(.route-marker--prior) {
  width: 16px;
  height: 16px;
  border-color: rgba(70, 82, 108, 0.7);
  background: rgba(95, 107, 133, 0.78);
  box-shadow: none;
  opacity: 0.8;
}

:global(.route-marker--prior span) {
  display: none;
}
</style>
