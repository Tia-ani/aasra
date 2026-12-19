(() => {
  const config = window.AASRA_CONFIG || {};
  const apiBase = (config.API_BASE_URL || "").replace(/\/+$/, "");
  const MAX_BYTES = 3 * 1024 * 1024;
  const ALLOWED_TYPES = new Set(["image/jpeg", "image/png"]);

  const form = document.getElementById("report-form");
  const photoInput = document.getElementById("report-photo");
  const photoPreview = document.getElementById("photo-preview");
  const locateBtn = document.getElementById("locate-btn");
  const locationStatus = document.getElementById("location-status");
  const latInput = document.getElementById("report-lat");
  const lngInput = document.getElementById("report-lng");
  const noteInput = document.getElementById("report-note");
  const noteCounter = document.getElementById("note-counter");
  const submitBtn = document.getElementById("report-submit-btn");
  const feedback = document.getElementById("report-feedback");

  let previewUrl = null;

  noteInput.addEventListener("input", () => {
    noteCounter.textContent = `${noteInput.value.length} / 200`;
  });

  photoInput.addEventListener("change", () => {
    if (previewUrl) {
      URL.revokeObjectURL(previewUrl);
      previewUrl = null;
    }
    const file = photoInput.files && photoInput.files[0];
    if (!file) {
      photoPreview.hidden = true;
      return;
    }
    if (!ALLOWED_TYPES.has(file.type)) {
      feedback.textContent = "Please choose a JPEG or PNG photo.";
      feedback.className = "card-feedback error";
      photoPreview.hidden = true;
      return;
    }
    if (file.size > MAX_BYTES) {
      feedback.textContent = "Photo must be 3 MB or smaller.";
      feedback.className = "card-feedback error";
      photoPreview.hidden = true;
      return;
    }
    feedback.textContent = "";
    previewUrl = URL.createObjectURL(file);
    photoPreview.src = previewUrl;
    photoPreview.hidden = false;
  });

  locateBtn.addEventListener("click", () => {
    if (!navigator.geolocation) {
      locationStatus.textContent = "Browser geolocation is not supported on this device.";
      return;
    }
    locateBtn.disabled = true;
    locationStatus.textContent = "Getting your GPS location…";

    navigator.geolocation.getCurrentPosition(
      (pos) => {
        latInput.value = pos.coords.latitude.toFixed(6);
        lngInput.value = pos.coords.longitude.toFixed(6);
        locationStatus.textContent = `Location captured (±${Math.round(pos.coords.accuracy)} m).`;
        locateBtn.disabled = false;
      },
      (err) => {
        locationStatus.textContent = `Could not get GPS location (${err.message}). You can enter Delhi coordinates manually for testing.`;
        locateBtn.disabled = false;
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 }
    );
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!apiBase) {
      feedback.textContent = "Set API_BASE_URL in frontend/config.js to submit reports.";
      feedback.className = "card-feedback error";
      return;
    }

    const file = photoInput.files && photoInput.files[0];
    if (!file) {
      feedback.textContent = "Please take or select a photo first.";
      feedback.className = "card-feedback error";
      return;
    }
    if (!ALLOWED_TYPES.has(file.type)) {
      feedback.textContent = "Photo must be JPEG or PNG.";
      feedback.className = "card-feedback error";
      return;
    }
    if (file.size > MAX_BYTES) {
      feedback.textContent = "Photo must be 3 MB or smaller.";
      feedback.className = "card-feedback error";
      return;
    }

    const lat = Number(latInput.value);
    const lng = Number(lngInput.value);
    if (!Number.isFinite(lat) || !Number.isFinite(lng)) {
      feedback.textContent = "Please capture or enter valid latitude and longitude.";
      feedback.className = "card-feedback error";
      return;
    }

    submitBtn.disabled = true;
    feedback.textContent = "Creating report…";
    feedback.className = "card-feedback";

    try {
      const createRes = await fetch(`${apiBase}/reports`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          lat,
          lng,
          note: noteInput.value.trim(),
          contentType: file.type,
        }),
      });
      const createData = await createRes.json().catch(() => ({}));
      if (!createRes.ok) {
        feedback.textContent = createData.error || `Could not create report (HTTP ${createRes.status}).`;
        feedback.className = "card-feedback error";
        return;
      }

      const upload = createData.upload;
      if (!upload || !upload.url || !upload.fields) {
        feedback.textContent = "Server did not return upload instructions.";
        feedback.className = "card-feedback error";
        return;
      }

      feedback.textContent = "Uploading private photo…";
      const formData = new FormData();
      Object.entries(upload.fields).forEach(([k, v]) => {
        formData.append(k, v);
      });
      formData.append("file", file);

      const uploadRes = await fetch(upload.url, {
        method: "POST",
        body: formData,
      });
      if (!uploadRes.ok) {
        feedback.textContent = `Photo upload failed (HTTP ${uploadRes.status}).`;
        feedback.className = "card-feedback error";
        return;
      }

      feedback.textContent =
        "Report submitted! The rescue team will verify it. Remember: this is a prototype — for real help call 14461.";
      feedback.className = "card-feedback success";
      form.reset();
      noteCounter.textContent = "0 / 200";
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
        previewUrl = null;
      }
      photoPreview.hidden = true;
    } catch (err) {
      feedback.textContent = `Network error (${err.message}).`;
      feedback.className = "card-feedback error";
    } finally {
      submitBtn.disabled = false;
    }
  });
})();
