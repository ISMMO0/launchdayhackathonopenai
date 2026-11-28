import { useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import { MapPin } from 'lucide-react'
import type { Company, Config } from './api'
import 'leaflet/dist/leaflet.css'

export function CompetitorMap({ companies, config, selected, onSelect }: {
  companies: Company[]
  config: Config
  selected: number | null
  onSelect: (id: number) => void
}) {
  const pinned = companies.flatMap((company, index) => company.pin ? [{ company, index, pin: company.pin }] : [])
  return (
    <section className="card map-card" aria-labelledby="map-title">
      <div className="section-title">
        <h2 id="map-title">Competitor map</h2>
        <p>{pinned.length} of {companies.length} competitors mapped</p>
      </div>
      {pinned.length > 0 ? <LeafletMap key={JSON.stringify(pinned.map(({ company, index, pin }) =>
        [company.id, company.name, index, pin.latitude, pin.longitude]))}
        companies={pinned} config={config} selected={selected} onSelect={onSelect} /> : (
        <div className="map-empty"><MapPin size={23} /><p>No verified coordinates are available yet.</p></div>
      )}
      {pinned.length > 0 && pinned.length < companies.length && <p className="map-note">Competitors without verified coordinates are listed below.</p>}
    </section>
  )
}

function LeafletMap({ companies, config, selected, onSelect }: {
  companies: { company: Company; index: number; pin: NonNullable<Company['pin']> }[]
  config: Config
  selected: number | null
  onSelect: (id: number) => void
}) {
  const container = useRef<HTMLDivElement>(null)
  const locations = useRef(companies)
  const markers = useRef(new Map<number, L.Marker>())
  const mapRef = useRef<L.Map | null>(null)
  const [tileError, setTileError] = useState(false)

  useEffect(() => {
    const current = container.current
    if (!current) return
    const map = L.map(current, { scrollWheelZoom: false })
    mapRef.current = map
    const tiles = L.tileLayer(config.map_tile_url, {
      maxZoom: 19, attribution: config.map_tile_attribution, referrerPolicy: 'strict-origin-when-cross-origin',
    }).addTo(map)
    tiles.on('tileerror', () => setTileError(true))
    tiles.on('tileload', () => setTileError(false))
    const markerMap = markers.current
    const bounds = L.latLngBounds([])
    for (const { company, index, pin } of locations.current) {
      const pos = L.latLng(pin.latitude, pin.longitude)
      const marker = L.marker(pos, {
        title: company.name,
        icon: L.divIcon({ className: 'pin-icon', html: String(index + 1), iconSize: [33, 33], iconAnchor: [16, 17] }),
      })
      const tooltip = document.createElement('span')
      tooltip.textContent = company.name
      marker.bindTooltip(tooltip, { direction: 'top', offset: [0, -14] })
      marker.on('click', () => onSelect(company.id)).addTo(map)
      markerMap.set(company.id, marker)
      bounds.extend(pos)
    }
    map.fitBounds(bounds, { maxZoom: locations.current.length === 1 ? 15 : 14, padding: [42, 42] })
    return () => {
      map.remove()
      markerMap.clear()
      mapRef.current = null
    }
  }, [config.map_tile_url, config.map_tile_attribution, onSelect])

  useEffect(() => {
    for (const [id, marker] of markers.current) {
      marker.getElement()?.classList.toggle('pin-selected', id === selected)
      marker.getElement()?.setAttribute('aria-pressed', String(id === selected))
      marker.setZIndexOffset(id === selected ? 500 : 0)
      if (id === selected) {
        marker.openTooltip()
        if (!mapRef.current?.getBounds().pad(-0.08).contains(marker.getLatLng())) {
          mapRef.current?.panTo(marker.getLatLng())
        }
      } else marker.closeTooltip()
    }
  }, [selected, config.map_tile_url, config.map_tile_attribution, onSelect])

  return <>
    <div className="map-container" aria-label="Map of verified competitor locations" ref={container} />
    {tileError && <p className="map-note" role="status">The basemap could not load. Verified pins and location sources are still available.</p>}
  </>
}
