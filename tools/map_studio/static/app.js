(() => {
  'use strict';

  const PATH_TYPES = ['INSIDE', 'BRIDGE', 'TUNNEL', 'OUTSIDE', 'BRIEFLY_OUTSIDE', 'STAIRS', 'ELEVATOR'];

  const state = {
    dataDir: '',
    revision: 0,
    undoDepth: 0,
    buildings: [],
    locations: [],
    paths: [],
    floorPlans: [],
    buildingById: new Map(),
    locationById: new Map(),
    pathById: new Map(),
    diagnostics: { total: 0, severity_counts: {}, code_counts: {}, issues: [] },
    activity: [],
    mode: 'select', // select | p2p | add_path | add_node | split_path | floorplan
    weather: 'snowy',
    floorFilter: 'ALL',
    selectedBuildings: [], // up to 2 building objects
    draftP2P: { points: [] },
    activeRoute: null,
    selectedEntity: null, // { type: 'path' | 'location', id }
    severityFilter: 'ALL',
    codeFilter: null,
    draftAddPath: { locA: null, waypoints: [], pathType: 'INSIDE' },
    draftSplit: { pathId: null, points: [], segmentTypes: ['INSIDE', 'BRIDGE', 'INSIDE'] },
    draftFloorPlan: { buildingName: 'B1', floor: 1, opacity: 0.78, corners: null },
  };

  // --- Map Initialization ---
  const map = L.map('map', {
    center: [43.4716, -80.5435],
    zoom: 17,
    maxZoom: 21,
    minZoom: 14,
  });

  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxNativeZoom: 19,
    maxZoom: 21,
    attribution: '&copy; OpenStreetMap contributors',
  }).addTo(map);

  // Zero-dependency 3-corner affine image overlay matching flutter_map RotatedOverlayImage
  const AffineImageOverlay = L.Layer.extend({
    initialize(url, corners, options = {}) {
      this._url = url;
      this._corners = corners; // { top_left, bottom_left, bottom_right }
      this._opacity = options.opacity ?? 0.85;
    },
    onAdd(targetMap) {
      this._map = targetMap;
      const img = document.createElement('img');
      img.className = 'floorplan-overlay-img leaflet-zoom-animated';
      img.src = this._url;
      img.style.opacity = String(this._opacity);
      img.draggable = false;
      this._img = img;
      const pane = targetMap.getPane('overlayPane');
      pane.appendChild(img);
      img.addEventListener('load', () => this._reset());
      targetMap.on('zoom viewreset zoomend moveend', this._reset, this);
      this._reset();
    },
    onRemove(targetMap) {
      targetMap.off('zoom viewreset zoomend moveend', this._reset, this);
      if (this._img && this._img.parentNode) {
        this._img.parentNode.removeChild(this._img);
      }
      this._img = null;
    },
    setOpacity(opacity) {
      this._opacity = opacity;
      if (this._img) this._img.style.opacity = String(opacity);
    },
    _reset() {
      if (!this._map || !this._img) return;
      const w = this._img.naturalWidth || 1000;
      const h = this._img.naturalHeight || 600;
      const pTL = this._map.latLngToLayerPoint(this._corners.top_left);
      const pBL = this._map.latLngToLayerPoint(this._corners.bottom_left);
      const pBR = this._map.latLngToLayerPoint(this._corners.bottom_right);
      const a = (pBR.x - pBL.x) / w;
      const b = (pBR.y - pBL.y) / w;
      const c = (pBL.x - pTL.x) / h;
      const d = (pBL.y - pTL.y) / h;
      const tx = pTL.x;
      const ty = pTL.y;
      this._img.style.width = `${w}px`;
      this._img.style.height = `${h}px`;
      this._img.style.transformOrigin = '0 0';
      this._img.style.transform = `matrix(${a}, ${b}, ${c}, ${d}, ${tx}, ${ty})`;
    },
  });

  const floorPlanLayer = L.layerGroup().addTo(map);
  const graphCasingLayer = L.layerGroup().addTo(map);
  const graphCoreLayer = L.layerGroup().addTo(map);
  const routeCasingLayer = L.layerGroup().addTo(map);
  const routeCoreLayer = L.layerGroup().addTo(map);
  const nodeLayer = L.layerGroup().addTo(map);
  const buildingLayer = L.layerGroup().addTo(map);
  const badgeLayer = L.layerGroup().addTo(map);
  const editOverlayLayer = L.layerGroup().addTo(map);

  // --- DOM Refs ---
  const el = {
    srStatus: document.getElementById('sr-status'),
    sseBadge: document.getElementById('sse-badge'),
    summaryPill: document.getElementById('summary-pill'),
    weatherSelect: document.getElementById('weather-select'),
    toggleAllPaths: document.getElementById('toggle-all-paths'),
    toggleNodes: document.getElementById('toggle-nodes'),
    toggleBadges: document.getElementById('toggle-badges'),
    toggleFloorplans: document.getElementById('toggle-floorplans'),
    filterFloor: document.getElementById('filter-floor'),
    filterPathType: document.getElementById('filter-path-type'),
    btnUndo: document.getElementById('btn-undo'),
    routeCard: document.getElementById('route-card'),
    routeCardTitle: document.getElementById('route-card-title'),
    routeWeatherBadge: document.getElementById('route-weather-badge'),
    routeCardMetrics: document.getElementById('route-card-metrics'),
    routeIssuesBanner: document.getElementById('route-issues-banner'),
    routeCardSteps: document.getElementById('route-card-steps'),
    btnClearRoute: document.getElementById('btn-clear-route'),
    modeBanner: document.getElementById('mode-banner'),
    modeBannerContent: document.getElementById('mode-banner-content'),
    routeStartSelect: document.getElementById('route-start-select'),
    routeEndSelect: document.getElementById('route-end-select'),
    btnSwapRoute: document.getElementById('btn-swap-route'),
    routeSegmentsPanel: document.getElementById('route-segments-panel'),
    inspectorContent: document.getElementById('inspector-content'),
    issuesCountBadge: document.getElementById('issues-count-badge'),
    issuesCodeSummary: document.getElementById('issues-code-summary'),
    issuesList: document.getElementById('issues-list'),
    btnDedupStairs: document.getElementById('btn-dedup-stairs'),
    feedList: document.getElementById('feed-list'),
    mcpDialog: document.getElementById('mcp-dialog'),
    mcpHttpSnippet: document.getElementById('mcp-http-snippet'),
    mcpStdioSnippet: document.getElementById('mcp-stdio-snippet'),
    confirmDialog: document.getElementById('confirm-dialog'),
    confirmMessage: document.getElementById('confirm-dialog-message'),
    confirmCascadeWrap: document.getElementById('confirm-cascade-wrap'),
    confirmCascadeCheckbox: document.getElementById('confirm-cascade-checkbox'),
  };

  function announce(text) {
    el.srStatus.textContent = text;
  }

  function escHtml(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function svgPathIcon(pathType, color = 'currentColor', size = 13) {
    if (pathType === 'BRIDGE') {
      return `<svg width="${size}" height="${size}" viewBox="0 0 16 16" fill="none" stroke="${color}" stroke-width="1.7" stroke-linecap="round"><path d="M1.5 5.5h13M3 5.5v7M13 5.5v7M3 12.2Q8 5 13 12.2"/></svg>`;
    }
    if (pathType === 'TUNNEL') {
      return `<svg width="${size}" height="${size}" viewBox="0 0 16 16" fill="none" stroke="${color}" stroke-width="1.7" stroke-linecap="round"><path d="M2.5 13V8a5.5 5.5 0 0 1 11 0v5M5.5 13l1.7-5.5M10.5 13L8.8 7.5"/></svg>`;
    }
    if (pathType === 'STAIRS') {
      return `<svg width="${size}" height="${size}" viewBox="0 0 16 16" fill="none" stroke="${color}" stroke-width="1.7" stroke-linecap="round"><path d="M2 13h3v-3h3V7h3V4h3"/></svg>`;
    }
    if (pathType === 'ELEVATOR') {
      return `<svg width="${size}" height="${size}" viewBox="0 0 16 16" fill="none" stroke="${color}" stroke-width="1.5" stroke-linecap="round"><rect x="3" y="2" width="10" height="12" rx="1.5"/><path d="M8 5l-2 2.5h4L8 5zM8 11l-2-2.5h4L8 11z"/></svg>`;
    }
    if (pathType === 'OUTSIDE' || pathType === 'BRIEFLY_OUTSIDE') {
      return `<svg width="${size}" height="${size}" viewBox="0 0 16 16" fill="none" stroke="${color}" stroke-width="1.7" stroke-linecap="round"><circle cx="8" cy="3.2" r="1.4"/><path d="M8 5.5l-2 4.5-2.5 3.5M8 5.5l2.5 4 2 4"/></svg>`;
    }
    if (pathType === 'INSIDE') {
      return `<svg width="${size}" height="${size}" viewBox="0 0 16 16" fill="none" stroke="${color}" stroke-width="1.7" stroke-linecap="round"><rect x="3" y="2.5" width="10" height="11" rx="1.5"/><path d="M6 8h4"/></svg>`;
    }
    return `<svg width="${size}" height="${size}" viewBox="0 0 16 16" fill="${color}"><circle cx="8" cy="8" r="3.5"/></svg>`;
  }

  async function api(url, options = {}) {
    const res = await fetch(url, {
      headers: { 'Content-Type': 'application/json' },
      ...options,
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    return data;
  }

  function isHubLocation(loc) {
    if (!loc.building_id) return false;
    const b = state.buildingById.get(loc.building_id);
    if (!b) return false;
    return map.distance([loc.lat, loc.lng], [b.lat, b.lng]) <= 5.5;
  }

  function getPathLatLngs(path) {
    const la = state.locationById.get(path.loc_a_id);
    const lb = state.locationById.get(path.loc_b_id);
    if (!la || !lb) return [];
    const wps = path.route && Array.isArray(path.route.route) ? path.route.route : [];
    return [[la.lat, la.lng], ...wps, [lb.lat, lb.lng]];
  }

  function polylineMidpoint(pts) {
    if (!pts.length) return null;
    if (pts.length === 1) return pts[0];
    let total = 0;
    const segs = [];
    for (let i = 0; i < pts.length - 1; i++) {
      const d = map.distance(pts[i], pts[i + 1]);
      segs.push(d);
      total += d;
    }
    if (total <= 0) return pts[Math.floor(pts.length / 2)];
    const half = total / 2;
    let walked = 0;
    for (let i = 0; i < segs.length; i++) {
      if (walked + segs[i] >= half && segs[i] > 0) {
        const t = (half - walked) / segs[i];
        return [
          pts[i][0] + (pts[i + 1][0] - pts[i][0]) * t,
          pts[i][1] + (pts[i + 1][1] - pts[i][1]) * t,
        ];
      }
      walked += segs[i];
    }
    return pts[Math.floor(pts.length / 2)];
  }

  function drawStyledPolyline(pts, pathType, casingTarget, coreTarget, opts = {}) {
    const isRoute = Boolean(opts.isRoute);
    const isSelected = Boolean(opts.isSelected);
    const opacity = opts.opacity ?? (isRoute ? 0.96 : 0.42);
    const weightBoost = isRoute ? 1.5 : 0;

    const bindClick = (poly) => {
      if (opts.onClick) {
        poly.on('click', (ev) => {
          L.DomEvent.stopPropagation(ev);
          opts.onClick(ev);
        });
      }
      if (opts.tooltip) {
        poly.bindTooltip(opts.tooltip, { sticky: true });
      }
    };

    if (isSelected) {
      L.polyline(pts, {
        color: '#f59e0b',
        weight: 12 + weightBoost,
        opacity: 0.45,
        interactive: false,
      }).addTo(casingTarget);
    }

    if (pathType === 'BRIDGE') {
      L.polyline(pts, {
        color: '#0f172a',
        weight: (isRoute ? 10 : 7) + weightBoost,
        opacity: isRoute ? 0.22 : 0.1,
        interactive: false,
      }).addTo(casingTarget);

      const outer = L.polyline(pts, {
        color: '#2457a7',
        weight: (isRoute ? 7.5 : 5) + weightBoost,
        opacity,
      }).addTo(casingTarget);

      const inner = L.polyline(pts, {
        color: '#dce8ff',
        weight: (isRoute ? 3.2 : 2) + weightBoost * 0.5,
        opacity: isRoute ? 0.98 : 0.72,
      }).addTo(coreTarget);

      bindClick(outer);
      bindClick(inner);
      return;
    }

    if (pathType === 'TUNNEL') {
      const casing = L.polyline(pts, {
        color: '#ffffff',
        weight: (isRoute ? 7 : 4.5) + weightBoost,
        opacity: isRoute ? 0.85 : 0.4,
      }).addTo(casingTarget);
      const core = L.polyline(pts, {
        color: '#2457a7',
        weight: (isRoute ? 4.5 : 3) + weightBoost * 0.5,
        dashArray: '8 6',
        opacity,
      }).addTo(coreTarget);
      bindClick(casing);
      bindClick(core);
      return;
    }

    if (pathType === 'OUTSIDE' || pathType === 'BRIEFLY_OUTSIDE') {
      const casing = L.polyline(pts, {
        color: '#ffffff',
        weight: (isRoute ? 7 : 4.5) + weightBoost,
        opacity: isRoute ? 0.88 : 0.35,
      }).addTo(casingTarget);
      const core = L.polyline(pts, {
        color: '#b95817',
        weight: (isRoute ? 4.5 : 2.8) + weightBoost * 0.5,
        dashArray: pathType === 'OUTSIDE' ? '2 7' : '5 5',
        lineCap: 'round',
        opacity,
      }).addTo(coreTarget);
      bindClick(casing);
      bindClick(core);
      return;
    }

    // INSIDE
    const casing = L.polyline(pts, {
      color: '#ffffff',
      weight: (isRoute ? 7.5 : 4.5) + weightBoost,
      opacity: isRoute ? 0.9 : 0.38,
    }).addTo(casingTarget);
    const core = L.polyline(pts, {
      color: '#2457a7',
      weight: (isRoute ? 4.5 : 2.8) + weightBoost * 0.5,
      opacity,
    }).addTo(coreTarget);
    bindClick(casing);
    bindClick(core);
  }

  // --- Data & Rendering ---
  async function refreshState({ keepSelection = true } = {}) {
    const data = await api('/api/state');
    state.dataDir = data.summary.data_dir;
    state.revision = data.summary.revision;
    state.undoDepth = data.summary.undo_depth;
    state.buildings = data.buildings;
    state.locations = data.locations;
    state.paths = data.paths;
    state.floorPlans = data.floor_plans || [];
    state.diagnostics = data.diagnostics;
    state.activity = data.studio?.activity || [];

    state.buildingById = new Map(state.buildings.map((b) => [b.id, b]));
    state.locationById = new Map(state.locations.map((l) => [l.id, l]));
    state.pathById = new Map(state.paths.map((p) => [p.id, p]));

    el.summaryPill.textContent = `${data.summary.buildings_count} bldgs · ${data.summary.locations_count} nodes · ${data.summary.paths_count} paths · ${state.floorPlans.length} plans`;
    el.btnUndo.textContent = `Undo (${state.undoDepth})`;
    el.btnUndo.disabled = state.undoDepth === 0;
    el.issuesCountBadge.textContent = String(state.diagnostics.total);

    populateBuildingSelects();
    updateMcpSnippets();

    if (keepSelection && state.selectedBuildings.length === 2) {
      await computeRoute(state.selectedBuildings[0].name, state.selectedBuildings[1].name, {
        fit: false,
      });
    } else if (!state.activeRoute && data.studio?.last_preview?.type === 'preview_route') {
      const lp = data.studio.last_preview;
      if (lp.start && lp.end) {
        state.weather = lp.weather || state.weather;
        el.weatherSelect.value = state.weather;
        await computeRoute(lp.start, lp.end, { fit: true });
      }
    }

    renderAll();
  }

  function populateBuildingSelects() {
    const curA = el.routeStartSelect.value || state.selectedBuildings[0]?.name || 'QNC';
    const curB = el.routeEndSelect.value || state.selectedBuildings[1]?.name || 'B1';
    const opts = state.buildings
      .map((b) => `<option value="${escHtml(b.name)}">${escHtml(b.name)} — ${escHtml(b.full_name)}</option>`)
      .join('');
    el.routeStartSelect.innerHTML = opts;
    el.routeEndSelect.innerHTML = opts;
    if (state.buildings.some((b) => b.name === curA)) el.routeStartSelect.value = curA;
    if (state.buildings.some((b) => b.name === curB)) el.routeEndSelect.value = curB;
  }

  function updateMcpSnippets() {
    const httpUrl = `${window.location.origin}/mcp`;
    el.mcpHttpSnippet.textContent = JSON.stringify(
      {
        mcpServers: {
          'watmap-studio': {
            url: httpUrl,
          },
        },
      },
      null,
      2
    );
    el.mcpStdioSnippet.textContent = JSON.stringify(
      {
        mcpServers: {
          'watmap-studio': {
            command: 'python',
            args: [
              'tools/map_studio/mcp_server.py',
              '--studio-url',
              window.location.origin,
            ],
          },
        },
      },
      null,
      2
    );
  }

  function renderAll() {
    renderMapLayers();
    renderRouteUI();
    renderInspector();
    renderIssues();
    renderFeed();
    renderModeBanner();
  }

  function floorPlanAssetUrl(imageAsset) {
    if (!imageAsset) return '';
    const prefix = 'assets/floorplans/';
    if (imageAsset.startsWith(prefix)) {
      return `/assets/floorplans/${imageAsset.slice(prefix.length)}`;
    }
    return `/${imageAsset.replace(/^\/+/, '')}`;
  }

  function matchesFloorFilter(locA, locB) {
    if (state.floorFilter === 'ALL') return true;
    const fl = Number(state.floorFilter);
    return Number(locA?.floor) === fl || Number(locB?.floor) === fl;
  }

  function renderMapLayers() {
    floorPlanLayer.clearLayers();
    graphCasingLayer.clearLayers();
    graphCoreLayer.clearLayers();
    routeCasingLayer.clearLayers();
    routeCoreLayer.clearLayers();
    nodeLayer.clearLayers();
    buildingLayer.clearLayers();
    badgeLayer.clearLayers();
    editOverlayLayer.clearLayers();

    const showAll = el.toggleAllPaths.checked;
    const showNodes = el.toggleNodes.checked;
    const showBadges = el.toggleBadges.checked;
    const showPlans = el.toggleFloorplans ? el.toggleFloorplans.checked : true;
    const typeFilter = el.filterPathType.value;

    // 0. Indoor Floor Plan Image Overlays
    if (showPlans && (map.getZoom() >= 17 || state.mode === 'floorplan' || state.floorFilter !== 'ALL')) {
      const plansByBuilding = new Map();
      for (const fp of state.floorPlans) {
        if (!plansByBuilding.has(fp.building_id)) plansByBuilding.set(fp.building_id, []);
        plansByBuilding.get(fp.building_id).push(fp);
      }
      for (const [bid, fps] of plansByBuilding.entries()) {
        const b = state.buildingById.get(bid);
        let chosen = null;
        if (state.mode === 'floorplan' && b && b.name === state.draftFloorPlan.buildingName) {
          chosen = fps.find((f) => Number(f.floor) === Number(state.draftFloorPlan.floor)) || fps[0];
        } else if (state.floorFilter !== 'ALL') {
          chosen = fps.find((f) => Number(f.floor) === Number(state.floorFilter));
        } else if (b) {
          chosen = fps.find((f) => Number(f.floor) === Number(b.main_floor)) || fps[0];
        }
        if (!chosen) continue;
        const useCorners =
          state.mode === 'floorplan' &&
          b &&
          b.name === state.draftFloorPlan.buildingName &&
          Number(chosen.floor) === Number(state.draftFloorPlan.floor) &&
          state.draftFloorPlan.corners
            ? state.draftFloorPlan.corners
            : chosen.corners;
        const opacity =
          state.mode === 'floorplan' && b && b.name === state.draftFloorPlan.buildingName
            ? state.draftFloorPlan.opacity
            : 0.9;
        new AffineImageOverlay(floorPlanAssetUrl(chosen.image_asset), useCorners, { opacity }).addTo(
          floorPlanLayer
        );
      }
    }

    const selectedPathId =
      state.selectedEntity?.type === 'path' ? state.selectedEntity.id : null;

    // 1. Background Campus Graph
    if (showAll) {
      for (const path of state.paths) {
        if (path.path_type === 'STAIRS' || path.path_type === 'ELEVATOR') continue;
        if (typeFilter !== 'ALL' && path.path_type !== typeFilter) continue;
        const la = state.locationById.get(path.loc_a_id);
        const lb = state.locationById.get(path.loc_b_id);
        const floorMatch = matchesFloorFilter(la, lb);
        if (!floorMatch && state.floorFilter !== 'ALL' && path.path_type === 'INSIDE') continue;
        const pts = getPathLatLngs(path);
        if (pts.length < 2) continue;

        drawStyledPolyline(pts, path.path_type, graphCasingLayer, graphCoreLayer, {
          isRoute: false,
          isSelected: path.id === selectedPathId,
          opacity: (state.activeRoute ? 0.25 : 0.65) * (floorMatch ? 1 : 0.28),
          tooltip: `${path.path_type}`,
          onClick: (ev) => handlePathClick(path, ev.latlng),
        });

        if (showBadges && !state.activeRoute && (path.path_type === 'BRIDGE' || path.path_type === 'TUNNEL')) {
          const mid = polylineMidpoint(pts);
          if (mid) addPathBadge(mid, path.path_type, path);
        }
      }
    }

    // 2. Active Route Overlay
    if (state.activeRoute && state.activeRoute.found) {
      for (const seg of state.activeRoute.segments) {
        if (seg.path_type === 'STAIRS' || seg.path_type === 'ELEVATOR' || seg.points.length < 2) continue;
        const pathObj = state.pathById.get(seg.path_id);
        drawStyledPolyline(seg.points, seg.path_type, routeCasingLayer, routeCoreLayer, {
          isRoute: true,
          isSelected: seg.path_id === selectedPathId,
          opacity: matchesFloorFilter(seg.loc_a, seg.loc_b) ? 0.96 : 0.3,
          onClick: (ev) => {
            if (pathObj) handlePathClick(pathObj, ev.latlng);
          },
        });

        if (showBadges && (seg.path_type === 'BRIDGE' || seg.path_type === 'TUNNEL') && seg.midpoint) {
          addPathBadge(seg.midpoint, seg.path_type, pathObj, seg.meters < 15);
        }
      }
    }

    // 3. Location Nodes (portals, outdoor junctions, indoor rooms/corridors)
    if (showNodes) {
      for (const loc of state.locations) {
        if (state.floorFilter !== 'ALL' && loc.building_id && Number(loc.floor) !== Number(state.floorFilter)) {
          continue;
        }
        const hub = isHubLocation(loc);
        const isEditMode = state.mode === 'add_path' || state.mode === 'add_node';
        if (hub && !isEditMode && state.selectedEntity?.id !== loc.id && !loc.kind) continue;
        if (loc.kind === 'room' && map.getZoom() < 18 && state.selectedEntity?.id !== loc.id) continue;

        const isNull = !loc.building_id;
        const isSelected = state.selectedEntity?.type === 'location' && state.selectedEntity.id === loc.id;
        const isDraftStart = state.draftAddPath.locA?.id === loc.id;
        const kindColor =
          loc.kind === 'room'
            ? '#6d3b9e'
            : loc.kind === 'stairs' || loc.kind === 'elevator'
              ? '#dc2626'
              : loc.kind === 'corridor'
                ? '#2563eb'
                : loc.kind === 'washroom'
                  ? '#0284c7'
                  : '#0d9488';
        const color = isDraftStart
          ? '#16a34a'
          : isSelected
            ? '#f59e0b'
            : isNull
              ? '#b95817'
              : kindColor;

        const marker = L.circleMarker([loc.lat, loc.lng], {
          radius: isSelected || isDraftStart ? 7 : loc.kind === 'room' ? 4 : 5,
          color: '#ffffff',
          weight: 2,
          fillColor: color,
          fillOpacity: 0.95,
        }).addTo(nodeLayer);

        const extraTag = loc.kind ? ` [${loc.kind}${loc.room_code ? ` ${loc.room_code}` : ''}]` : '';
        marker.bindTooltip(`${loc.name} (F${loc.floor})${extraTag}${isNull ? ' [no building]' : ''}`);
        marker.on('click', (ev) => {
          L.DomEvent.stopPropagation(ev);
          handleLocationClick(loc);
        });
      }
    }

    // 4. Building Markers (WatMap style)
    const selectedBids = new Set(state.selectedBuildings.map((b) => b.id));
    for (const b of state.buildings) {
      const isSel = selectedBids.has(b.id);
      const icon = L.divIcon({
        className: '',
        iconSize: isSel ? [32, 32] : [28, 28],
        iconAnchor: isSel ? [16, 16] : [14, 14],
        html: `<div class="bldg-chip ${isSel ? 'selected' : ''}">${escHtml(b.name)}</div>`,
      });
      const marker = L.marker([b.lat, b.lng], { icon, zIndexOffset: isSel ? 500 : 100 }).addTo(
        buildingLayer
      );
      marker.bindTooltip(`${b.name} — ${b.full_name}`);
      marker.on('click', (ev) => {
        L.DomEvent.stopPropagation(ev);
        handleBuildingClick(b);
      });
    }

    // 5. Editing Overlays (draggable waypoint handles / draft add-path / draft split)
    renderEditOverlays();
  }

  function addPathBadge(latlng, pathType, pathObj, dimmed = false) {
    const icon = L.divIcon({
      className: '',
      iconSize: [22, 22],
      iconAnchor: [11, 11],
      html: `<div class="path-badge" style="opacity:${dimmed ? 0.55 : 1}" title="${escHtml(pathType)}${dimmed ? ' (<15m hidden in WatMap)' : ''}">${svgPathIcon(pathType, '#2457a7', 12)}</div>`,
    });
    const m = L.marker(latlng, { icon, zIndexOffset: 300 }).addTo(badgeLayer);
    if (pathObj) {
      m.on('click', (ev) => {
        L.DomEvent.stopPropagation(ev);
        handlePathClick(pathObj, ev.latlng);
      });
    }
  }

  function renderEditOverlays() {
    // Selected path draggable vertex handles (in select mode)
    if (state.mode === 'select' && state.selectedEntity?.type === 'path') {
      const path = state.pathById.get(state.selectedEntity.id);
      if (path && path.path_type !== 'STAIRS') {
        const la = state.locationById.get(path.loc_a_id);
        const lb = state.locationById.get(path.loc_b_id);
        if (la && lb) {
          const wps = path.route && Array.isArray(path.route.route) ? [...path.route.route] : [];
          const full = [[la.lat, la.lng], ...wps, [lb.lat, lb.lng]];

          // Existing vertex handles (drag to move, right-click to remove)
          wps.forEach((wp, idx) => {
            const hIcon = L.divIcon({
              className: '',
              iconSize: [12, 12],
              iconAnchor: [6, 6],
              html: '<div class="vertex-handle" title="Drag to move · Right-click to delete"></div>',
            });
            const m = L.marker(wp, { icon: hIcon, draggable: true, zIndexOffset: 900 }).addTo(
              editOverlayLayer
            );
            m.on('dragend', async () => {
              const pos = m.getLatLng();
              const nextWps = wps.map((p, i) => (i === idx ? [pos.lat, pos.lng] : p));
              await savePathWaypoints(path.id, nextWps);
            });
            m.on('contextmenu', async (ev) => {
              L.DomEvent.stopPropagation(ev);
              const nextWps = wps.filter((_, i) => i !== idx);
              await savePathWaypoints(path.id, nextWps);
            });
          });

          // Ghost mid-segment handles to insert new waypoint
          for (let i = 0; i < full.length - 1; i++) {
            const mid = [
              (full[i][0] + full[i + 1][0]) / 2,
              (full[i][1] + full[i + 1][1]) / 2,
            ];
            const gIcon = L.divIcon({
              className: '',
              iconSize: [12, 12],
              iconAnchor: [6, 6],
              html: '<div class="ghost-handle" title="Click to insert waypoint"></div>',
            });
            const gm = L.marker(mid, { icon: gIcon, zIndexOffset: 800 }).addTo(editOverlayLayer);
            gm.on('click', async (ev) => {
              L.DomEvent.stopPropagation(ev);
              const nextWps = [...wps.slice(0, i), mid, ...wps.slice(i)];
              await savePathWaypoints(path.id, nextWps);
            });
          }
        }
      }
    }

    // Add Path draft preview
    if (state.mode === 'add_path' && state.draftAddPath.locA) {
      const pts = [
        [state.draftAddPath.locA.lat, state.draftAddPath.locA.lng],
        ...state.draftAddPath.waypoints,
      ];
      if (pts.length >= 2) {
        L.polyline(pts, { color: '#16a34a', weight: 4, dashArray: '6 4' }).addTo(editOverlayLayer);
      }
      state.draftAddPath.waypoints.forEach((wp, idx) => {
        L.circleMarker(wp, {
          radius: 5,
          color: '#fff',
          weight: 2,
          fillColor: '#16a34a',
          fillOpacity: 1,
        })
          .bindTooltip(`Waypoint #${idx + 1}`)
          .addTo(editOverlayLayer);
      });
    }

    // Split Path draft preview
    if (state.mode === 'split_path' && state.draftSplit.pathId) {
      const path = state.pathById.get(state.draftSplit.pathId);
      if (path) {
        const pts = getPathLatLngs(path);
        L.polyline(pts, { color: '#dc2626', weight: 7, opacity: 0.35 }).addTo(editOverlayLayer);
        state.draftSplit.points.forEach((sp, idx) => {
          const icon = L.divIcon({
            className: '',
            iconSize: [18, 18],
            iconAnchor: [9, 9],
            html: `<div class="split-pin">${idx + 1}</div>`,
          });
          L.marker(sp, { icon, zIndexOffset: 950 }).addTo(editOverlayLayer);
        });
      }
    }

    // Point-to-Point markers
    if (state.mode === 'p2p' && state.draftP2P.points.length) {
      state.draftP2P.points.forEach((pt, idx) => {
        L.circleMarker(pt, {
          radius: 7,
          color: '#fff',
          weight: 2,
          fillColor: idx === 0 ? '#16a34a' : '#7c3aed',
          fillOpacity: 1,
        })
          .bindTooltip(idx === 0 ? 'Start Point' : 'End Point')
          .addTo(editOverlayLayer);
      });
    }

    // Floor Plan 3-corner draggable calibration handles
    if (state.mode === 'floorplan' && state.draftFloorPlan.corners) {
      const c = state.draftFloorPlan.corners;
      const cornerDefs = [
        { key: 'top_left', label: 'TL' },
        { key: 'bottom_left', label: 'BL' },
        { key: 'bottom_right', label: 'BR' },
      ];
      const tr = [
        c.top_left[0] - c.bottom_left[0] + c.bottom_right[0],
        c.top_left[1] - c.bottom_left[1] + c.bottom_right[1],
      ];
      L.polygon([c.top_left, c.bottom_left, c.bottom_right, tr], {
        color: '#2457a7',
        weight: 1.5,
        dashArray: '5 4',
        fill: false,
        interactive: false,
      }).addTo(editOverlayLayer);

      cornerDefs.forEach(({ key, label }) => {
        const icon = L.divIcon({
          className: '',
          iconSize: [24, 24],
          iconAnchor: [12, 12],
          html: `<div class="fp-corner-handle">${label}</div>`,
        });
        const m = L.marker(c[key], { icon, draggable: true, zIndexOffset: 980 }).addTo(
          editOverlayLayer
        );
        m.on('dragend', () => {
          const pos = m.getLatLng();
          state.draftFloorPlan.corners[key] = [
            Number(pos.lat.toFixed(7)),
            Number(pos.lng.toFixed(7)),
          ];
          renderAll();
        });
      });

      const centerPt = [
        (c.top_left[0] + c.bottom_right[0]) / 2,
        (c.top_left[1] + c.bottom_right[1]) / 2,
      ];
      const moveIcon = L.divIcon({
        className: '',
        iconSize: [24, 24],
        iconAnchor: [12, 12],
        html: '<div class="fp-center-handle" title="Drag to translate entire floor plan">✥</div>',
      });
      const cm = L.marker(centerPt, { icon: moveIcon, draggable: true, zIndexOffset: 970 }).addTo(
        editOverlayLayer
      );
      cm.on('dragend', () => {
        const pos = cm.getLatLng();
        const dLat = pos.lat - centerPt[0];
        const dLng = pos.lng - centerPt[1];
        for (const k of ['top_left', 'bottom_left', 'bottom_right']) {
          state.draftFloorPlan.corners[k] = [
            Number((c[k][0] + dLat).toFixed(7)),
            Number((c[k][1] + dLng).toFixed(7)),
          ];
        }
        renderAll();
      });
    }
  }

  function syncDraftFloorPlan() {
    const b = state.buildings.find((x) => x.name === state.draftFloorPlan.buildingName);
    if (!b) return;
    const fp = state.floorPlans.find(
      (f) => f.building_id === b.id && Number(f.floor) === Number(state.draftFloorPlan.floor)
    );
    if (fp) {
      state.draftFloorPlan.corners = JSON.parse(JSON.stringify(fp.corners));
    } else {
      const sibling = state.floorPlans.find((f) => f.building_id === b.id);
      if (sibling) {
        state.draftFloorPlan.corners = JSON.parse(JSON.stringify(sibling.corners));
      } else {
        state.draftFloorPlan.corners = {
          top_left: [b.lat + 0.00025, b.lng - 0.00045],
          bottom_left: [b.lat - 0.00025, b.lng - 0.00045],
          bottom_right: [b.lat - 0.00025, b.lng + 0.00045],
        };
      }
    }
  }

  // --- Interaction Handlers ---
  function setMode(nextMode) {
    state.mode = nextMode;
    document.querySelectorAll('.mode-btn').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.mode === nextMode);
    });
    if (nextMode !== 'p2p') {
      state.draftP2P = { points: [] };
    }
    if (nextMode !== 'add_path') {
      state.draftAddPath = { locA: null, waypoints: [], pathType: state.draftAddPath.pathType };
    }
    if (nextMode !== 'split_path') {
      state.draftSplit = { pathId: null, points: [], segmentTypes: ['INSIDE', 'BRIDGE', 'INSIDE'] };
    }
    if (nextMode === 'floorplan') {
      syncDraftFloorPlan();
      const fp = state.floorPlans.find(
        (f) =>
          f.building_name === state.draftFloorPlan.buildingName &&
          Number(f.floor) === Number(state.draftFloorPlan.floor)
      );
      if (fp) {
        map.flyTo(
          [(fp.bounds.north + fp.bounds.south) / 2, (fp.bounds.east + fp.bounds.west) / 2],
          Math.max(map.getZoom(), 19),
          { duration: 0.35 }
        );
      }
    }
    renderAll();
  }

  function switchTab(tabName) {
    document.querySelectorAll('.tab-btn').forEach((b) => {
      const active = b.dataset.tab === tabName;
      b.classList.toggle('active', active);
      b.setAttribute('aria-selected', String(active));
    });
    document.querySelectorAll('.tab-panel').forEach((p) => {
      p.classList.toggle('active', p.id === `tab-${tabName}`);
    });
  }

  async function handleBuildingClick(b) {
    if (state.mode === 'add_path') {
      const mainLoc =
        state.locations.find((l) => l.building_id === b.id && l.floor === b.main_floor) ||
        state.locations.find((l) => l.building_id === b.id);
      if (mainLoc) await handleLocationClick(mainLoc);
      return;
    }
    if (state.mode !== 'select') return;

    if (state.selectedBuildings.length === 2) {
      state.selectedBuildings = [b];
      state.activeRoute = null;
      renderAll();
      return;
    }
    if (state.selectedBuildings.length === 1 && state.selectedBuildings[0].id === b.id) {
      state.selectedBuildings = [];
      state.activeRoute = null;
      renderAll();
      return;
    }
    state.selectedBuildings.push(b);
    if (state.selectedBuildings.length === 2) {
      el.routeStartSelect.value = state.selectedBuildings[0].name;
      el.routeEndSelect.value = state.selectedBuildings[1].name;
      await computeRoute(state.selectedBuildings[0].name, state.selectedBuildings[1].name, {
        fit: false,
      });
    } else {
      renderAll();
    }
  }

  async function handleLocationClick(loc) {
    if (state.mode === 'add_path') {
      if (!state.draftAddPath.locA) {
        state.draftAddPath.locA = loc;
        state.draftAddPath.waypoints = [];
        renderAll();
        return;
      }
      if (state.draftAddPath.locA.id === loc.id) return;
      const created = await api('/api/paths', {
        method: 'POST',
        body: JSON.stringify({
          loc_a_id: state.draftAddPath.locA.id,
          loc_b_id: loc.id,
          path_type: state.draftAddPath.pathType,
          waypoints: state.draftAddPath.waypoints,
        }),
      });
      state.draftAddPath = { locA: null, waypoints: [], pathType: state.draftAddPath.pathType };
      state.selectedEntity = { type: 'path', id: created.id };
      setMode('select');
      switchTab('inspector');
      await refreshState();
      return;
    }

    state.selectedEntity = { type: 'location', id: loc.id };
    switchTab('inspector');
    renderAll();
  }

  function handlePathClick(path, latlng) {
    if (state.mode === 'split_path') {
      if (!state.draftSplit.pathId) {
        state.draftSplit.pathId = path.id;
        state.draftSplit.points = [];
        const midType = path.path_type === 'TUNNEL' ? 'TUNNEL' : 'BRIDGE';
        state.draftSplit.segmentTypes = ['INSIDE', midType, 'INSIDE'];
        renderAll();
        return;
      }
      if (state.draftSplit.pathId === path.id && latlng) {
        addSplitPoint([latlng.lat, latlng.lng]);
        return;
      }
    }

    state.selectedEntity = { type: 'path', id: path.id };
    switchTab('inspector');
    renderAll();
  }

  function addSplitPoint(pt) {
    if (state.draftSplit.points.length >= 2) return;
    state.draftSplit.points.push(pt);
    const p = state.pathById.get(state.draftSplit.pathId);
    const baseMid = p && p.path_type === 'TUNNEL' ? 'TUNNEL' : 'BRIDGE';
    if (state.draftSplit.points.length === 1) {
      state.draftSplit.segmentTypes = ['INSIDE', baseMid];
    } else {
      state.draftSplit.segmentTypes = ['INSIDE', baseMid, 'INSIDE'];
    }
    renderAll();
  }

  map.on('click', async (ev) => {
    const pt = [ev.latlng.lat, ev.latlng.lng];
    if (state.mode === 'p2p') {
      if (state.draftP2P.points.length >= 2) {
        state.draftP2P.points = [pt];
        state.activeRoute = null;
        renderAll();
        return;
      }
      state.draftP2P.points.push(pt);
      if (state.draftP2P.points.length === 2) {
        const [a, b] = state.draftP2P.points;
        const data = await api(
          `/api/route-points?slat=${a[0]}&slng=${a[1]}&elat=${b[0]}&elng=${b[1]}&weather=${encodeURIComponent(state.weather)}`
        );
        state.selectedBuildings = [];
        state.activeRoute = data;
      }
      renderAll();
      return;
    }

    if (state.mode === 'add_node') {
      const name = `NODE-${String(state.locations.length + 1).padStart(3, '0')}`;
      const loc = await api('/api/locations', {
        method: 'POST',
        body: JSON.stringify({ name, lat: pt[0], lng: pt[1], floor: 1, building: null }),
      });
      state.selectedEntity = { type: 'location', id: loc.id };
      setMode('select');
      switchTab('inspector');
      await refreshState();
      return;
    }

    if (state.mode === 'add_path' && state.draftAddPath.locA) {
      state.draftAddPath.waypoints.push(pt);
      renderAll();
      return;
    }

    if (state.mode === 'split_path' && state.draftSplit.pathId) {
      addSplitPoint(pt);
    }
  });

  async function computeRoute(startName, endName, { fit = true } = {}) {
    const bStart = state.buildings.find((b) => b.name === startName);
    const bEnd = state.buildings.find((b) => b.name === endName);
    if (bStart && bEnd) {
      state.selectedBuildings = [bStart, bEnd];
    }
    el.routeStartSelect.value = startName;
    el.routeEndSelect.value = endName;

    const data = await api(
      `/api/route?start=${encodeURIComponent(startName)}&end=${encodeURIComponent(endName)}&weather=${encodeURIComponent(state.weather)}`
    );
    state.activeRoute = data;

    if (fit && data.found && data.segments.length) {
      const allPts = data.segments.flatMap((s) => s.points || []);
      if (allPts.length >= 2) {
        map.fitBounds(allPts, { padding: [70, 70], maxZoom: 18 });
      }
    }
    renderAll();
  }

  async function savePathWaypoints(pathId, waypoints) {
    await api(`/api/paths/${encodeURIComponent(pathId)}`, {
      method: 'PATCH',
      body: JSON.stringify({ waypoints }),
    });
    await refreshState();
  }

  // --- UI Renderers ---
  function renderRouteUI() {
    const r = state.activeRoute;
    if (!r) {
      el.routeCard.classList.add('hidden');
      el.routeSegmentsPanel.innerHTML =
        '<p class="empty-hint">Click two buildings on the map or pick a preset above to inspect every route segment and detect modeling issues.</p>';
      return;
    }

    el.routeCard.classList.remove('hidden');
    el.routeCardTitle.textContent = `${r.start_building.name} → ${r.end_building.name}`;
    el.routeWeatherBadge.textContent = r.weather;

    if (!r.found) {
      el.routeCardMetrics.textContent = 'Route not found';
      el.routeIssuesBanner.classList.add('hidden');
      el.routeCardSteps.innerHTML = `<div class="empty-hint">${escHtml(r.reason || 'Disconnected buildings.')}</div>`;
      el.routeSegmentsPanel.innerHTML = `<p class="empty-hint">No path connects these buildings.</p>`;
      return;
    }

    el.routeCardMetrics.textContent = `${r.total_minutes} min · ${Math.round(r.total_meters)} m · ${r.segments.length} segs`;

    if (r.route_issues && r.route_issues.length > 0) {
      el.routeIssuesBanner.classList.remove('hidden');
      el.routeIssuesBanner.innerHTML = `<strong>${r.route_issues.length} issue(s) on this route:</strong> ${escHtml(r.route_issues[0].title)}`;
    } else {
      el.routeIssuesBanner.classList.add('hidden');
    }

    el.routeCardSteps.innerHTML = r.steps
      .map((s) => {
        const iconColor =
          s.path_type === 'OUTSIDE' || s.path_type === 'BRIEFLY_OUTSIDE'
            ? '#b95817'
            : s.is_end
              ? '#7c3aed'
              : '#2457a7';
        return `<div class="route-step-row">
          <span class="route-step-icon">${svgPathIcon(s.path_type || (s.is_start ? 'START' : 'END'), iconColor, 13)}</span>
          <span>${escHtml(s.prefix)} <strong>${escHtml(s.highlight)}</strong></span>
        </div>`;
      })
      .join('');

    const issueHtml = (r.route_issues || [])
      .map(
        (iss) => `<div class="issue-card" data-focus='${JSON.stringify(iss.focus_latlng || null)}' data-path-id="${escHtml(iss.path_id || '')}" data-loc-id="${escHtml(iss.location_id || '')}">
          <div class="issue-top">
            <span>${escHtml(iss.title)}</span>
            <span class="sev-pill sev-${escHtml(iss.severity)}">${escHtml(iss.severity)}</span>
          </div>
          <div class="issue-detail">${escHtml(iss.detail)}</div>
        </div>`
      )
      .join('');

    const segHtml = r.segments
      .map(
        (seg, idx) => `<div class="segment-card" data-path-id="${escHtml(seg.path_id)}">
          <div class="segment-top">
            <span>#${idx + 1} ${escHtml(seg.path_type)}: ${escHtml(seg.loc_a.name)} → ${escHtml(seg.loc_b.name)}</span>
            <span>${Math.round(seg.meters)}m</span>
          </div>
          <div class="segment-meta">
            Straight: ${Math.round(seg.straight_meters)}m · Time: ${Math.round(seg.seconds)}s
            ${seg.dropped_by_formatter ? ' · <strong>Step dropped (null building_id)</strong>' : ''}
          </div>
        </div>`
      )
      .join('');

    el.routeSegmentsPanel.innerHTML = `
      ${issueHtml ? `<h3 class="section-title">Route Issues (${r.route_issues.length})</h3>${issueHtml}` : ''}
      <h3 class="section-title">Segments (${r.segments.length})</h3>
      ${segHtml}
    `;

    el.routeSegmentsPanel.querySelectorAll('.segment-card').forEach((card) => {
      card.addEventListener('click', () => {
        const p = state.pathById.get(card.dataset.pathId);
        if (p) {
          state.selectedEntity = { type: 'path', id: p.id };
          const mid = polylineMidpoint(getPathLatLngs(p));
          if (mid) map.setView(mid, Math.max(map.getZoom(), 18));
          switchTab('inspector');
          renderAll();
        }
      });
    });

    el.routeSegmentsPanel.querySelectorAll('.issue-card').forEach((card) => {
      card.addEventListener('click', () => {
        const focus = JSON.parse(card.dataset.focus || 'null');
        if (focus) map.setView(focus, 18);
        if (card.dataset.pathId) {
          state.selectedEntity = { type: 'path', id: card.dataset.pathId };
          switchTab('inspector');
        } else if (card.dataset.locId) {
          state.selectedEntity = { type: 'location', id: card.dataset.locId };
          switchTab('inspector');
        }
        renderAll();
      });
    });
  }

  function renderInspector() {
    const sel = state.selectedEntity;
    if (!sel) {
      el.inspectorContent.innerHTML =
        '<p class="empty-hint">Click any path polyline or location node on the map to inspect coordinates, change path types, drag waypoints, or split edges.</p>';
      return;
    }

    if (sel.type === 'path') {
      const p = state.pathById.get(sel.id);
      if (!p) {
        el.inspectorContent.innerHTML = '<p class="empty-hint">Path no longer exists.</p>';
        return;
      }
      const la = state.locationById.get(p.loc_a_id);
      const lb = state.locationById.get(p.loc_b_id);
      const wps = p.route && Array.isArray(p.route.route) ? p.route.route : [];
      const typeOpts = PATH_TYPES.map(
        (t) => `<option value="${t}" ${p.path_type === t ? 'selected' : ''}>${t}</option>`
      ).join('');
      const bOpts = ['<option value="">(none / null)</option>']
        .concat(
          state.buildings.map(
            (b) =>
              `<option value="${escHtml(b.id)}" ${p.building_id === b.id ? 'selected' : ''}>${escHtml(b.name)}</option>`
          )
        )
        .join('');

      el.inspectorContent.innerHTML = `
        <h2 class="section-title">Path Inspector</h2>
        <div class="muted-text" style="margin-bottom:8px;">
          <code>${escHtml(p.id)}</code><br>
          <strong>${escHtml(la?.name || p.loc_a_id)}</strong> ↔ <strong>${escHtml(lb?.name || p.loc_b_id)}</strong>
        </div>
        <div class="form-grid">
          <label class="field">
            <span>Path Type</span>
            <select id="insp-path-type">${typeOpts}</select>
          </label>
          <label class="field">
            <span>Building (usually STAIRS only)</span>
            <select id="insp-path-building">${bOpts}</select>
          </label>
        </div>
        <div class="muted-text">Waypoints (${wps.length}) — drag blue dots on map or click dashed midpoint dots to insert:</div>
        <div class="waypoint-list">
          ${wps
            .map(
              (wp, i) => `<div class="waypoint-row">
                <span>#${i + 1} ${wp[0].toFixed(6)}, ${wp[1].toFixed(6)}</span>
                <button type="button" class="icon-btn wp-del" data-idx="${i}" title="Remove waypoint">✕</button>
              </div>`
            )
            .join('') || '<div class="empty-hint">Direct straight line (0 intermediate waypoints).</div>'}
        </div>
        <div class="action-row">
          <button type="button" id="btn-save-path" class="btn btn-primary">Save Path</button>
          ${
            p.path_type !== 'STAIRS'
              ? '<button type="button" id="btn-split-this-path" class="btn btn-secondary">Split This Path</button>'
              : ''
          }
          <button type="button" id="btn-delete-path" class="btn btn-danger">Delete</button>
        </div>
      `;

      document.getElementById('btn-save-path').addEventListener('click', async () => {
        const nextType = document.getElementById('insp-path-type').value;
        const nextBid = document.getElementById('insp-path-building').value || null;
        await api(`/api/paths/${encodeURIComponent(p.id)}`, {
          method: 'PATCH',
          body: JSON.stringify({ path_type: nextType, building: nextBid }),
        });
        await refreshState();
      });

      el.inspectorContent.querySelectorAll('.wp-del').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const idx = Number(btn.dataset.idx);
          const nextWps = wps.filter((_, i) => i !== idx);
          await savePathWaypoints(p.id, nextWps);
        });
      });

      const splitBtn = document.getElementById('btn-split-this-path');
      if (splitBtn) {
        splitBtn.addEventListener('click', () => {
          setMode('split_path');
          state.draftSplit.pathId = p.id;
          state.draftSplit.points = [];
          const midType = p.path_type === 'TUNNEL' ? 'TUNNEL' : 'BRIDGE';
          state.draftSplit.segmentTypes = ['INSIDE', midType, 'INSIDE'];
          renderAll();
        });
      }

      document.getElementById('btn-delete-path').addEventListener('click', async () => {
        const ok = await confirmDelete(`Delete path ${la?.name || ''} ↔ ${lb?.name || ''}?`, false);
        if (!ok.confirmed) return;
        await api(`/api/paths/${encodeURIComponent(p.id)}`, { method: 'DELETE' });
        state.selectedEntity = null;
        await refreshState();
      });
      return;
    }

    if (sel.type === 'location') {
      const loc = state.locationById.get(sel.id);
      if (!loc) {
        el.inspectorContent.innerHTML = '<p class="empty-hint">Location no longer exists.</p>';
        return;
      }
      const bOpts = ['<option value="">(none / outdoor junction)</option>']
        .concat(
          state.buildings.map(
            (b) =>
              `<option value="${escHtml(b.id)}" ${loc.building_id === b.id ? 'selected' : ''}>${escHtml(b.name)}</option>`
          )
        )
        .join('');
      const connected = state.paths.filter((p) => p.loc_a_id === loc.id || p.loc_b_id === loc.id);

      el.inspectorContent.innerHTML = `
        <h2 class="section-title">Location Inspector</h2>
        <div class="muted-text" style="margin-bottom:8px;"><code>${escHtml(loc.id)}</code></div>
        <div class="form-grid">
          <label class="field full">
            <span>Name</span>
            <input type="text" id="insp-loc-name" value="${escHtml(loc.name)}">
          </label>
          <label class="field">
            <span>Latitude</span>
            <input type="number" step="0.000001" id="insp-loc-lat" value="${loc.lat}">
          </label>
          <label class="field">
            <span>Longitude</span>
            <input type="number" step="0.000001" id="insp-loc-lng" value="${loc.lng}">
          </label>
          <label class="field">
            <span>Floor</span>
            <input type="number" id="insp-loc-floor" value="${loc.floor}">
          </label>
          <label class="field">
            <span>Building</span>
            <select id="insp-loc-building">${bOpts}</select>
          </label>
          <label class="field">
            <span>Kind</span>
            <input type="text" id="insp-loc-kind" value="${escHtml(loc.kind || '')}" placeholder="hub/corridor/room/stairs/elevator/portal">
          </label>
          <label class="field">
            <span>Room Code</span>
            <input type="text" id="insp-loc-room" value="${escHtml(loc.room_code || '')}" placeholder="e.g. 168, 271">
          </label>
        </div>
        <div class="action-row">
          <button type="button" id="btn-save-loc" class="btn btn-primary">Save Location</button>
          <button type="button" id="btn-delete-loc" class="btn btn-danger">Delete</button>
        </div>
        <h3 class="section-title" style="margin-top:14px;">Connected Paths (${connected.length})</h3>
        ${connected
          .map((cp) => {
            const otherId = cp.loc_a_id === loc.id ? cp.loc_b_id : cp.loc_a_id;
            const other = state.locationById.get(otherId);
            return `<div class="segment-card conn-path" data-path-id="${escHtml(cp.id)}">
              <div class="segment-top">
                <span>${escHtml(cp.path_type)} ↔ ${escHtml(other?.name || otherId)}</span>
              </div>
            </div>`;
          })
          .join('')}
      `;

      document.getElementById('btn-save-loc').addEventListener('click', async () => {
        await api(`/api/locations/${encodeURIComponent(loc.id)}`, {
          method: 'PATCH',
          body: JSON.stringify({
            name: document.getElementById('insp-loc-name').value,
            lat: Number(document.getElementById('insp-loc-lat').value),
            lng: Number(document.getElementById('insp-loc-lng').value),
            floor: Number(document.getElementById('insp-loc-floor').value),
            building: document.getElementById('insp-loc-building').value || null,
            kind: document.getElementById('insp-loc-kind').value.trim() || null,
            room_code: document.getElementById('insp-loc-room').value.trim() || null,
          }),
        });
        await refreshState();
      });

      document.getElementById('btn-delete-loc').addEventListener('click', async () => {
        const res = await confirmDelete(
          `Delete location ${loc.name}? (${connected.length} attached path(s))`,
          connected.length > 0
        );
        if (!res.confirmed) return;
        await api(
          `/api/locations/${encodeURIComponent(loc.id)}?cascade=${res.cascade ? 'true' : 'false'}`,
          { method: 'DELETE' }
        );
        state.selectedEntity = null;
        await refreshState();
      });

      el.inspectorContent.querySelectorAll('.conn-path').forEach((card) => {
        card.addEventListener('click', () => {
          state.selectedEntity = { type: 'path', id: card.dataset.pathId };
          renderAll();
        });
      });
    }
  }

  function renderIssues() {
    const codes = state.diagnostics.code_counts || {};
    el.issuesCodeSummary.innerHTML = Object.entries(codes)
      .map(
        ([code, cnt]) =>
          `<button type="button" class="chip-btn ${state.codeFilter === code ? 'active' : ''}" data-code="${escHtml(code)}">${escHtml(code)} (${cnt})</button>`
      )
      .join('');

    el.issuesCodeSummary.querySelectorAll('.chip-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.codeFilter = state.codeFilter === btn.dataset.code ? null : btn.dataset.code;
        renderIssues();
      });
    });

    const filtered = (state.diagnostics.issues || []).filter((iss) => {
      if (state.severityFilter !== 'ALL' && iss.severity !== state.severityFilter) return false;
      if (state.codeFilter && iss.code !== state.codeFilter) return false;
      return true;
    });

    el.issuesList.innerHTML =
      filtered
        .map(
          (iss) => `<div class="issue-card" data-type="${escHtml(iss.entity_type)}" data-id="${escHtml(iss.entity_id)}" data-focus='${JSON.stringify(iss.focus_latlng || null)}'>
            <div class="issue-top">
              <span>${escHtml(iss.title)}</span>
              <span class="sev-pill sev-${escHtml(iss.severity)}">${escHtml(iss.severity)}</span>
            </div>
            <div class="issue-detail">${escHtml(iss.code)} · ${escHtml(iss.detail)}</div>
          </div>`
        )
        .join('') || '<p class="empty-hint">No diagnostics match the active filter.</p>';

    el.issuesList.querySelectorAll('.issue-card').forEach((card) => {
      card.addEventListener('click', () => {
        const focus = JSON.parse(card.dataset.focus || 'null');
        if (focus) map.setView(focus, 18);
        if (card.dataset.type === 'path' || card.dataset.type === 'location') {
          state.selectedEntity = { type: card.dataset.type, id: card.dataset.id };
          switchTab('inspector');
          renderAll();
        }
      });
    });
  }

  function renderFeed() {
    el.feedList.innerHTML =
      state.activity
        .map(
          (ev) => `<div class="feed-item" data-focus='${JSON.stringify(ev.focus_latlng || null)}'>
            <div class="feed-top">
              <span>${escHtml(ev.message || ev.type)}</span>
              <span class="sev-pill sev-info">${escHtml((ev.source || 'sys').toUpperCase())}</span>
            </div>
            <div class="feed-detail">${escHtml(ev.timestamp || '')} · rev ${escHtml(ev.revision ?? state.revision)}</div>
          </div>`
        )
        .join('') || '<p class="empty-hint">No events yet. Trigger an MCP tool or edit the map to see live events.</p>';

    el.feedList.querySelectorAll('.feed-item').forEach((item) => {
      item.addEventListener('click', () => {
        const focus = JSON.parse(item.dataset.focus || 'null');
        if (focus) map.setView(focus, 18);
      });
    });
  }

  function renderModeBanner() {
    if (state.mode === 'select') {
      el.modeBanner.classList.add('hidden');
      return;
    }
    el.modeBanner.classList.remove('hidden');

    if (state.mode === 'p2p') {
      el.modeBannerContent.innerHTML = `
        <strong>Point-to-Point Mode:</strong> Click any 2 points on the map (${state.draftP2P.points.length}/2 placed) to test arbitrary coordinate routing.
        <button type="button" id="banner-cancel-mode" class="btn btn-secondary btn-sm">Cancel</button>
      `;
    } else if (state.mode === 'add_node') {
      el.modeBannerContent.innerHTML = `
        <strong>Add Node Mode:</strong> Click anywhere on the map to place a new Location node.
        <button type="button" id="banner-cancel-mode" class="btn btn-secondary btn-sm">Cancel</button>
      `;
    } else if (state.mode === 'add_path') {
      const opts = PATH_TYPES.filter((t) => t !== 'STAIRS')
        .map((t) => `<option value="${t}" ${state.draftAddPath.pathType === t ? 'selected' : ''}>${t}</option>`)
        .join('');
      const msg = state.draftAddPath.locA
        ? `Start: <strong>${escHtml(state.draftAddPath.locA.name)}</strong> · ${state.draftAddPath.waypoints.length} waypoint(s) · Click map for waypoints or click destination node.`
        : 'Click a start node or building chip on the map.';
      el.modeBannerContent.innerHTML = `
        <strong>Add Path:</strong>
        <select id="banner-add-type" class="compact-select">${opts}</select>
        <span>${msg}</span>
        <button type="button" id="banner-cancel-mode" class="btn btn-secondary btn-sm">Cancel</button>
      `;
      document.getElementById('banner-add-type').addEventListener('change', (e) => {
        state.draftAddPath.pathType = e.target.value;
      });
    } else if (state.mode === 'split_path') {
      if (!state.draftSplit.pathId) {
        el.modeBannerContent.innerHTML = `
          <strong>Split Path Mode:</strong> Click any non-stair path polyline on the map to begin splitting it at building portals.
          <button type="button" id="banner-cancel-mode" class="btn btn-secondary btn-sm">Cancel</button>
        `;
      } else {
        const segSelectors = state.draftSplit.segmentTypes
          .map(
            (st, idx) => `<select class="compact-select split-seg-select" data-idx="${idx}">
              ${PATH_TYPES.filter((t) => t !== 'STAIRS')
                .map((t) => `<option value="${t}" ${st === t ? 'selected' : ''}>${t}</option>`)
                .join('')}
            </select>`
          )
          .join(' → ');
        el.modeBannerContent.innerHTML = `
          <strong>Split Path:</strong>
          <span>${state.draftSplit.points.length}/2 cut point(s) placed. Click along path to add cuts.</span>
          ${state.draftSplit.points.length > 0 ? `<span>Segments: ${segSelectors}</span>` : ''}
          ${
            state.draftSplit.points.length > 0
              ? '<button type="button" id="btn-apply-split" class="btn btn-primary btn-sm">Apply Split</button>'
              : ''
          }
          <button type="button" id="banner-cancel-mode" class="btn btn-secondary btn-sm">Cancel</button>
        `;
        el.modeBannerContent.querySelectorAll('.split-seg-select').forEach((sel) => {
          sel.addEventListener('change', () => {
            state.draftSplit.segmentTypes[Number(sel.dataset.idx)] = sel.value;
          });
        });
        const applyBtn = document.getElementById('btn-apply-split');
        if (applyBtn) {
          applyBtn.addEventListener('click', async () => {
            const res = await api(`/api/paths/${encodeURIComponent(state.draftSplit.pathId)}/split`, {
              method: 'POST',
              body: JSON.stringify({
                split_points: state.draftSplit.points,
                segment_types: state.draftSplit.segmentTypes,
              }),
            });
            state.selectedEntity = res.created_paths?.[0]
              ? { type: 'path', id: res.created_paths[0].id }
              : null;
            setMode('select');
            switchTab('inspector');
            await refreshState();
          });
        }
      }
    } else if (state.mode === 'floorplan') {
      const bOpts = state.buildings
        .map(
          (b) =>
            `<option value="${escHtml(b.name)}" ${b.name === state.draftFloorPlan.buildingName ? 'selected' : ''}>${escHtml(b.name)}</option>`
        )
        .join('');
      const existing = state.floorPlans.find(
        (f) =>
          f.building_name === state.draftFloorPlan.buildingName &&
          Number(f.floor) === Number(state.draftFloorPlan.floor)
      );
      el.modeBannerContent.innerHTML = `
        <strong>Floor Plan Calibration:</strong>
        <select id="fp-bldg-select" class="compact-select">${bOpts}</select>
        <input id="fp-floor-input" type="number" class="compact-select" style="width:58px;" value="${state.draftFloorPlan.floor}" title="Floor number">
        <label style="display:flex;align-items:center;gap:4px;">Opacity
          <input id="fp-opacity" type="range" min="0.2" max="1" step="0.05" value="${state.draftFloorPlan.opacity}" style="width:70px;">
        </label>
        <button type="button" id="fp-save-btn" class="btn btn-primary btn-sm" ${existing ? '' : 'disabled title="Register FloorPlan entry via process_floorplan / MCP first"'}>Save Corners</button>
        <button type="button" id="banner-cancel-mode" class="btn btn-secondary btn-sm">Done</button>
      `;
      document.getElementById('fp-bldg-select').addEventListener('change', (e) => {
        state.draftFloorPlan.buildingName = e.target.value;
        syncDraftFloorPlan();
        renderAll();
      });
      document.getElementById('fp-floor-input').addEventListener('change', (e) => {
        state.draftFloorPlan.floor = Number(e.target.value);
        syncDraftFloorPlan();
        renderAll();
      });
      document.getElementById('fp-opacity').addEventListener('input', (e) => {
        state.draftFloorPlan.opacity = Number(e.target.value);
        renderMapLayers();
      });
      const saveFpBtn = document.getElementById('fp-save-btn');
      if (saveFpBtn && existing) {
        saveFpBtn.addEventListener('click', async () => {
          const c = state.draftFloorPlan.corners;
          await api('/api/floor-plans', {
            method: 'POST',
            body: JSON.stringify({
              id: existing.id,
              building: existing.building_name,
              floor: existing.floor,
              floor_label: existing.floor_label,
              image_asset: existing.image_asset,
              image_width: existing.image_width,
              image_height: existing.image_height,
              top_left: c.top_left,
              bottom_left: c.bottom_left,
              bottom_right: c.bottom_right,
            }),
          });
          await refreshState();
        });
      }
    }

    const cancelBtn = document.getElementById('banner-cancel-mode');
    if (cancelBtn) {
      cancelBtn.addEventListener('click', () => setMode('select'));
    }
  }

  // --- Dialogs (Modern Web Guidance compliant) ---
  el.mcpDialog.addEventListener('close', () => {
    el.mcpDialog.returnValue = '';
  });

  if (!('commandForElement' in HTMLButtonElement.prototype)) {
    document.getElementById('btn-mcp-modal').addEventListener('click', () => {
      el.mcpDialog.showModal();
    });
  }

  function confirmDelete(message, showCascade) {
    return new Promise((resolve) => {
      el.confirmMessage.textContent = message;
      el.confirmCascadeWrap.classList.toggle('hidden', !showCascade);
      el.confirmCascadeCheckbox.checked = false;

      const onClose = () => {
        el.confirmDialog.removeEventListener('close', onClose);
        const rv = el.confirmDialog.returnValue;
        el.confirmDialog.returnValue = '';
        resolve({
          confirmed: rv === 'confirm',
          cascade: el.confirmCascadeCheckbox.checked,
        });
      };
      el.confirmDialog.addEventListener('close', onClose);
      el.confirmDialog.showModal();
    });
  }

  // --- Event Listeners ---
  document.querySelectorAll('.mode-btn').forEach((btn) => {
    btn.addEventListener('click', () => setMode(btn.dataset.mode));
  });

  document.querySelectorAll('.tab-btn').forEach((btn) => {
    btn.addEventListener('click', () => switchTab(btn.dataset.tab));
  });

  document.querySelectorAll('.severity-filters .chip-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.severityFilter = btn.dataset.sev;
      document
        .querySelectorAll('.severity-filters .chip-btn')
        .forEach((b) => b.classList.toggle('active', b === btn));
      renderIssues();
    });
  });

  document.querySelectorAll('.route-preset').forEach((btn) => {
    btn.addEventListener('click', () => computeRoute(btn.dataset.start, btn.dataset.end, { fit: true }));
  });

  el.routeStartSelect.addEventListener('change', () =>
    computeRoute(el.routeStartSelect.value, el.routeEndSelect.value, { fit: true })
  );
  el.routeEndSelect.addEventListener('change', () =>
    computeRoute(el.routeStartSelect.value, el.routeEndSelect.value, { fit: true })
  );
  el.btnSwapRoute.addEventListener('click', () =>
    computeRoute(el.routeEndSelect.value, el.routeStartSelect.value, { fit: true })
  );

  el.weatherSelect.addEventListener('change', async () => {
    state.weather = el.weatherSelect.value;
    if (state.selectedBuildings.length === 2) {
      await computeRoute(state.selectedBuildings[0].name, state.selectedBuildings[1].name, {
        fit: false,
      });
    }
  });

  [el.toggleAllPaths, el.toggleNodes, el.toggleBadges, el.toggleFloorplans, el.filterPathType].forEach((ctrl) => {
    if (ctrl) ctrl.addEventListener('change', renderMapLayers);
  });

  if (el.filterFloor) {
    el.filterFloor.addEventListener('change', () => {
      state.floorFilter = el.filterFloor.value;
      renderMapLayers();
    });
  }

  map.on('zoomend', renderMapLayers);

  el.btnClearRoute.addEventListener('click', () => {
    state.selectedBuildings = [];
    state.activeRoute = null;
    renderAll();
  });

  el.btnUndo.addEventListener('click', async () => {
    await api('/api/undo', { method: 'POST', body: '{}' });
    await refreshState();
  });

  el.btnDedupStairs.addEventListener('click', async () => {
    await api('/api/deduplicate', {
      method: 'POST',
      body: JSON.stringify({ path_type: 'STAIRS', dry_run: false }),
    });
    await refreshState();
  });

  // --- SSE Real-time Sync ---
  function connectSSE() {
    const es = new EventSource('/api/events');
    es.onopen = () => {
      el.sseBadge.className = 'status-pill status-live';
      el.sseBadge.textContent = `Live · rev ${state.revision}`;
    };
    es.onerror = () => {
      el.sseBadge.className = 'status-pill status-connecting';
      el.sseBadge.textContent = 'Reconnecting...';
    };
    es.onmessage = async (msg) => {
      try {
        const ev = JSON.parse(msg.data);
        if (ev.type === 'connected') {
          el.sseBadge.className = 'status-pill status-live';
          el.sseBadge.textContent = `Live · rev ${ev.revision}`;
          return;
        }
        if (ev.type === 'graph_changed') {
          announce(ev.message || 'Map data updated');
          await refreshState();
          el.sseBadge.textContent = `Live · rev ${state.revision}`;
          if (ev.focus_latlng && ev.source === 'mcp') {
            map.flyTo(ev.focus_latlng, Math.max(map.getZoom(), 18), { duration: 0.45 });
          }
          return;
        }
        if (ev.type === 'preview_route') {
          announce(ev.message || 'Route preview updated');
          state.weather = ev.weather || state.weather;
          el.weatherSelect.value = state.weather;
          await computeRoute(ev.start, ev.end, { fit: true });
          const data = await api('/api/state');
          state.activity = data.studio?.activity || state.activity;
          renderFeed();
          return;
        }
        if (ev.type === 'focus_entity') {
          announce(ev.message || 'Focused entity');
          if (ev.entity_type && ev.entity_id) {
            state.selectedEntity = { type: ev.entity_type, id: ev.entity_id };
            switchTab('inspector');
          }
          if (ev.focus_latlng) {
            map.flyTo(ev.focus_latlng, ev.zoom || 18, { duration: 0.45 });
          }
          const data = await api('/api/state');
          state.activity = data.studio?.activity || state.activity;
          renderAll();
        }
      } catch (err) {
        console.error('SSE handler error:', err);
      }
    };
  }

  // --- Boot ---
  (async () => {
    await refreshState({ keepSelection: false });
    if (!state.activeRoute) {
      await computeRoute('QNC', 'B1', { fit: true });
    }
    connectSSE();
  })();
})();
