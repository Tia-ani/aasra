(() => {
  const config = window.AASRA_CONFIG || {};
  const apiBase = (config.API_BASE_URL || "").replace(/\/+$/, "");

  const listEl = document.getElementById("shelter-list");
  const filtersEl = document.getElementById("area-filters");
  const statusEl = document.getElementById("status-message");
  const dataSourceEl = document.getElementById("data-source");
  const refreshBtn = document.getElementById("refresh-btn");

  let allShelters = [];
  let selectedArea = "All";

  function setStatus(message, isError = false) {
    statusEl.textContent = message;
    statusEl.className = isError ? "status-message error" : "status-message";
  }

  function bedStatus(freeBeds) {
    if (freeBeds <= 0) return { cls: "beds-none", label: "Full" };
    if (freeBeds <= 5) return { cls: "beds-low", label: "Few beds" };
    return { cls: "beds-high", label: "Beds free" };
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

    listEl.innerHTML = "";

    if (!filtered.length) {
      setStatus("No shelters found for this area.");
      return;
    }

    setStatus(`Showing ${filtered.length} shelter${filtered.length === 1 ? "" : "s"}.`);

    filtered.forEach((shelter) => {
      const freeBeds = Number(shelter.freeBeds ?? 0);
      const capacity = Number(shelter.capacity ?? 0);

      const card = document.createElement("article");
      card.className = "shelter-card";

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

      const address = document.createElement("p");
      address.className = "shelter-address";
      address.textContent = shelter.address;

      const footer = document.createElement("div");
      footer.className = "card-footer";

      const capText = document.createElement("span");
      capText.textContent = `Capacity: ${capacity} (DUSIB)`;
      footer.appendChild(capText);

      if (shelter.lat != null && shelter.lng != null) {
        const mapLink = document.createElement("a");
        mapLink.className = "map-link";
        mapLink.href = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(
          `${shelter.lat},${shelter.lng}`
        )}`;
        mapLink.target = "_blank";
        mapLink.rel = "noopener noreferrer";
        mapLink.textContent = "Open in Maps →";
        footer.appendChild(mapLink);
      }

      card.appendChild(top);
      card.appendChild(address);
      card.appendChild(footer);
      listEl.appendChild(card);
    });
  }

  async function loadShelters() {
    setStatus("Loading shelters…");
    listEl.innerHTML = "";

    const endpoint = apiBase ? `${apiBase}/shelters` : "../seed/shelters.json";
    dataSourceEl.textContent = apiBase
      ? `Connected to API: ${apiBase}/shelters`
      : "Local preview mode (reading seed/shelters.json). Set API_BASE_URL in frontend/config.js after deploying.";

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
