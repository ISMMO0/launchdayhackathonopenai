import { Component, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import L from 'leaflet'
import type { Company, Config, MapData } from './api'
import 'leaflet/dist/leaflet.css'

export const AREA_LETTERS = ['A', 'B', 'C']

/**
 * One map for the market: the founder's target area (amber outline), the Strategist's suggested areas
 * (lettered, violet) and competitors with verified coordinates (numbered). Everything drawn comes from
 * OpenStreetMap matches or saved pins; nothing is placed by guesswork.
 */
export function MarketMap({ companies, config, data, selected, onSelect }: {
  companies: Company[]
  config: Config
  data: MapData | null
  selected: number | null
  onSelect: (index: number) => void
}) {
  const container = useRef<HTMLDivElement>(null)
  const mapRef = useRef<L.Map | null>(null)
  const areaLayers = useRef(new Map<number, L.Layer & { getBounds?: () => L.LatLngBounds; getLatLng?: () => L.LatLng }>())
  const [tileError, setTileError] = useState(false)

  useEffect(() => {
    const current = container.current
    if (!current) return
    const map = L.map(current, { scrollWheelZoom: false, zoomControl: true })
    mapRef.current = map
    const tiles = L.tileLayer(config.map_tile_url, {
      maxZoom: 19, attribution: config.map_tile_attribution, referrerPolicy: 'strict-origin-when-cross-origin',
    }).addTo(map)
    tiles.on('tileerror', () => setTileError(true))
    tiles.on('tileload', () => setTileError(false))
    const bounds = L.latLngBounds([])
    const layers = areaLayers.current

    if (data?.target) {
      const target = data.target
      const shape = target.geojson
        ? L.geoJSON(target.geojson, { style: { color: '#ffb829', weight: 2, dashArray: '6 6', fillColor: '#ffb829', fillOpacity: 0.06 } })
        : L.rectangle([[target.bbox[0], target.bbox[2]], [target.bbox[1], target.bbox[3]]],
          { color: '#ffb829', weight: 2, dashArray: '6 6', fillOpacity: 0.04 })
      shape.bindTooltip(`Your target area: ${data.location}`, { sticky: true }).addTo(map)
      bounds.extend([[target.bbox[0], target.bbox[2]], [target.bbox[1], target.bbox[3]]])
    }

    data?.areas.forEach((area, index) => {
      const place = area.place
      if (!place) return
      const letter = AREA_LETTERS[index]
      const zone = place.geojson && place.geojson.type !== 'Point'
        ? L.geoJSON(place.geojson, { style: { color: '#9b7bff', weight: 2, fillColor: '#8052ff', fillOpacity: 0.22 } })
        : L.circle([place.latitude, place.longitude], { radius: 350, color: '#9b7bff', weight: 2, fillColor: '#8052ff', fillOpacity: 0.22 })
      zone.on('click', () => onSelect(index)).addTo(map)
      const label = L.marker([place.latitude, place.longitude], {
        title: area.name, keyboard: true,
        icon: L.divIcon({ className: 'area-icon', html: letter, iconSize: [30, 30], iconAnchor: [15, 15] }),
      })
      const tooltip = document.createElement('span')
      tooltip.textContent = `${letter} · ${area.name} (suggested)`
      label.bindTooltip(tooltip, { direction: 'top', offset: [0, -14] }).on('click', () => onSelect(index)).addTo(map)
      layers.set(index, zone)
      // Computed from the data: Leaflet cannot measure a circle before the map has a view (that crashed the page).
      bounds.extend([[place.bbox[0], place.bbox[2]], [place.bbox[1], place.bbox[3]]])
      bounds.extend(L.latLng(place.latitude, place.longitude).toBounds(700))
    })

    companies.forEach((company, index) => {
      if (!company.pin) return
      const position = L.latLng(company.pin.latitude, company.pin.longitude)
      const tooltip = document.createElement('span')
      tooltip.textContent = company.name
      L.marker(position, {
        title: company.name,
        icon: L.divIcon({ className: 'pin-icon', html: String(index + 1), iconSize: [30, 30], iconAnchor: [15, 15] }),
      }).bindTooltip(tooltip, { direction: 'top', offset: [0, -14] }).addTo(map)
      bounds.extend(position)
    })

    if (bounds.isValid()) map.fitBounds(bounds, { padding: [36, 36], maxZoom: 15 })
    else map.setView([20, 0], 2)
    return () => {
      map.remove()
      layers.clear()
      mapRef.current = null
    }
  }, [companies, config.map_tile_url, config.map_tile_attribution, data, onSelect])

  useEffect(() => {
    if (selected === null) return
    const layer = areaLayers.current.get(selected)
    const place = data?.areas[selected]?.place
    if (!layer || !place || !mapRef.current) return
    mapRef.current.flyToBounds([[place.bbox[0], place.bbox[2]], [place.bbox[1], place.bbox[3]]], { padding: [60, 60], maxZoom: 16, duration: 0.8 })
  }, [selected, data])

  return <>
    <div className="market-map" ref={container} aria-label="Map of the target area, suggested areas and competitors" />
    {tileError && <p className="map-note" role="status">The basemap could not load. Areas and sources are still listed below.</p>}
  </>
}

/** Keeps a map failure inside the Map panel instead of unmounting the whole page. */
export class MapBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    return this.state.failed
      ? <p className="map-note" role="alert">The map could not be drawn. The areas and sources are still listed below.</p>
      : this.props.children
  }
}
