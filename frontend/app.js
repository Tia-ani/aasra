(() => {
  const config = window.AASRA_CONFIG || {};
  const apiBase = (config.API_BASE_URL || "").replace(/\/+$/, "");

  const listEl = document.getElementById("shelter-list");
  const filtersEl = document.getElementById("area-filters");
  const statusEl = document.getElementById("status-message");
  const refreshBtn = document.getElementById("refresh-btn");
  const mapSectionEl = document.getElementById("map-section");
  const mapContainerEl = document.getElementById("shelter-map");

  const OLD_DELHI_CENTER = [28.657, 77.22];

  let allShelters = [];
  let selectedArea = "All";
  let map = null;
  let markersLayer = null;
  const markersById = new Map();

  function setStatus(message, isError = false) {
    statusEl.textContent = message;
    statusEl.className = isError ? "status-message error" : "status-message";
  }

  function bedStatus(freeBeds) {
    if (freeBeds <= 0) {
      return { cls: "beds-none", label: "Full", stroke: "#b42318", fill: "#dc2626" };
    }
    if (freeBeds <= 5) {
      return { cls: "beds-low", label: "Few beds", stroke: "#9a5200", fill: "#d97706" };
    }
    return { cls: "beds-high", label: "Beds free", stroke: "#146c37", fill: "#16a34a" };
  }

  function initMap() {
    if (!mapContainerEl || typeof window.L === "undefined") {
      if (mapSectionEl) {
        mapSectionEl.innerHTML =
          '<p class="map-fallback">Map unavailable right now — showing shelter list below.</p>';
      }
      return false;
    }
    if (map) return true;

    try {
      map = window.L.map(mapContainerEl, { scrollWheelZoom: false }).setView(
        OLD_DELHI_CENTER,
        14
      );
      window.L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution:
          '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap contributors</a>',
      }).addTo(map);
      markersLayer = window.L.layerGroup().addTo(map);
      return true;
    } catch (_err) {
      if (mapSectionEl) {
        mapSectionEl.innerHTML =
          '<p class="map-fallback">Map unavailable right now — showing shelter list below.</p>';
      }
      map = null;
      return false;
    }
  }

  function buildPopupNode(shelter, freeBeds, statusInfo) {
    const wrap = document.createElement("div");
    wrap.className = "map-popup";

    const title = document.createElement("strong");
    title.textContent = shelter.name;
    wrap.appendChild(title);

    const areaLine = document.createElement("div");
    areaLine.className = "popup-meta";
    areaLine.textContent = shelter.area || "";
    wrap.appendChild(areaLine);

    const bedsLine = document.createElement("div");
    bedsLine.className = "popup-beds";
    bedsLine.textContent = `${freeBeds} free · ${statusInfo.label} (simulated)`;
    wrap.appendChild(bedsLine);

    const mapLink = document.createElement("a");
    mapLink.href = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(
      `${shelter.lat},${shelter.lng}`
    )}`;
    mapLink.target = "_blank";
    mapLink.rel = "noopener noreferrer";
    mapLink.textContent = "Open in Google Maps →";
    wrap.appendChild(mapLink);

    return wrap;
  }

  function renderMap(shelters) {
    if (!initMap() || !markersLayer) return;

    markersLayer.clearLayers();
    markersById.clear();

    const coords = [];
    shelters.forEach((shelter) => {
      if (shelter.lat == null || shelter.lng == null) return;
      const lat = Number(shelter.lat);
      const lng = Number(shelter.lng);
      if (!Number.isFinite(lat) || !Number.isFinite(lng)) return;

      const freeBeds = Number(shelter.freeBeds ?? 0);
      const statusInfo = bedStatus(freeBeds);

      const marker = window.L.circleMarker([lat, lng], {
        radius: 10,
        color: statusInfo.stroke,
        weight: 2,
        fillColor: statusInfo.fill,
        fillOpacity: 0.85,
      });
      marker.bindPopup(buildPopupNode(shelter, freeBeds, statusInfo));
      marker.addTo(markersLayer);

      markersById.set(shelter.shelterId, { marker, lat, lng });
      coords.push([lat, lng]);
    });

    if (coords.length > 1) {
      map.fitBounds(coords, { padding: [28, 28], maxZoom: 15 });
    } else if (coords.length === 1) {
      map.setView(coords[0], 15);
    } else {
      map.setView(OLD_DELHI_CENTER, 14);
    }
  }

  function focusShelterOnMap(shelterId) {
    if (!map) return;
    const entry = markersById.get(shelterId);
    if (!entry) return;
    mapSectionEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
    map.setView([entry.lat, entry.lng], 16, { animate: true });
    entry.marker.openPopup();
  }

  function renderFilters() {
    const areas = ["All", ...new Set(allShelters.map((s) => s.area).filter(Boolean))];
    filtersEl.innerHTML = "";
    areas.forEach((area) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `pill${area === selectedArea ? " active" : ""}`;
      btn.textContent = area;
      btn.addEventListener("click", () => {
        selectedArea = area;
        renderFilters();
        renderShelters();
      });
      filtersEl.appendChild(btn);
    });
  }

  function renderShelters() {
    const filtered =
      selectedArea === "All"
        ? allShelters
        : allShelters.filter((s) => s.area === selectedArea);

    renderMap(filtered);
    listEl.innerHTML = "";

    if (!filtered.length) {
      setStatus("No shelters found for this area.");
      return;
    }

    setStatus(`Showing ${filtered.length} shelter${filtered.length === 1 ? "" : "s"}.`);

    filtered.forEach((shelter) => {
      const freeBeds = Number(shelter.freeBeds ?? 0);
      const capacity = Number(shelter.capacity ?? 0);
      const hasCoords = shelter.lat != null && shelter.lng != null;

      const card = document.createElement("article");
      card.className = hasCoords ? "shelter-card shelter-card-clickable" : "shelter-card";
      if (hasCoords) {
        card.title = "Tap to centre this shelter on the map";
        card.addEventListener("click", (e) => {
          if (e.target && e.target.closest("a")) return;
          focusShelterOnMap(shelter.shelterId);
        });
      }

      const top = document.createElement("div");
      top.className = "card-top";

      const info = document.createElement("div");
      const name = document.createElement("h3");
      name.className = "shelter-name";
      name.textContent = shelter.name;

      const meta = document.createElement("div");
      meta.className = "meta-row";

      const areaTag = document.createElement("span");
      areaTag.className = "tag";
      areaTag.textContent = shelter.area;
      meta.appendChild(areaTag);

      if (shelter.nsCode) {
        const codeTag = document.createElement("span");
        codeTag.className = "tag";
        codeTag.textContent = `NS ${shelter.nsCode}`;
        meta.appendChild(codeTag);
      }

      info.appendChild(name);
      info.appendChild(meta);

      const statusInfo = bedStatus(freeBeds);
      const badge = document.createElement("div");
      badge.className = `beds-badge ${statusInfo.cls}`;
      badge.setAttribute("aria-label", `${freeBeds} simulated free beds — ${statusInfo.label}`);
      const count = document.createElement("strong");
      count.textContent = String(freeBeds);
      const label = document.createElement("span");
      label.textContent = statusInfo.label;
      const simTag = document.createElement("small");
      simTag.textContent = "simulated";
      badge.appendChild(count);
      badge.appendChild(label);
      badge.appendChild(simTag);

      top.appendChild(info);
      top.appendChild(badge);

      card.appendChild(top);

      // Avoid repeating address when it is identical to the shelter name (plus ", Delhi")
      const normName = (shelter.name || "").trim().toLowerCase();
      const normAddr = (shelter.address || "")
        .trim()
        .toLowerCase()
        .replace(/,\s*delhi$/, "");
      if (shelter.address && normAddr && normAddr !== normName) {
        const address = document.createElement("p");
        address.className = "shelter-address";
        address.textContent = shelter.address;
        card.appendChild(address);
      }

      const footer = document.createElement("div");
      footer.className = "card-inline-footer";

      const capText = document.createElement("span");
      capText.textContent = `Capacity: ${capacity} (DUSIB)`;
      footer.appendChild(capText);

      const mapLink = document.createElement("a");
      mapLink.className = "map-link";
      const mapQuery = hasCoords
        ? `${shelter.lat},${shelter.lng}`
        : shelter.address || `${shelter.name}, Delhi`;
      mapLink.href = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(
        mapQuery
      )}`;
      mapLink.target = "_blank";
      mapLink.rel = "noopener noreferrer";
      mapLink.textContent = "Open in Maps";
      footer.appendChild(mapLink);

      card.appendChild(footer);
      listEl.appendChild(card);
    });
  }

  async function loadShelters() {
    setStatus("Loading shelters...");
    listEl.innerHTML = "";

    const endpoint = apiBase ? `${apiBase}/shelters` : "../seed/shelters.json";

    try {
      const res = await fetch(endpoint, { cache: "no-store" });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const data = await res.json();
      allShelters = Array.isArray(data.shelters) ? data.shelters : [];
      allShelters.sort((a, b) => Number(b.freeBeds || 0) - Number(a.freeBeds || 0));
      renderFilters();
      renderShelters();
    } catch (err) {
      setStatus(`Could not load shelters (${err.message}).`, true);
    }
  }

  refreshBtn.addEventListener("click", loadShelters);
  loadShelters();
})();
