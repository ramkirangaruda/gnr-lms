// "Scan QR code" / "Upload a photo" on the public /verify/ page.
// Uses the browser's BarcodeDetector when it can read QR codes, otherwise the self-hosted jsQR
// (loaded only on first use). Everything runs in the browser: no image leaves the device.
(function () {
  const root = document.getElementById("qr-scan");
  if (!root) return;
  const jsqrUrl = root.dataset.jsqr;
  const panel = document.getElementById("qr-panel");
  const video = document.getElementById("qr-video");
  const status = document.getElementById("qr-status");
  const startBtn = document.getElementById("qr-start");
  const stopBtn = document.getElementById("qr-stop");
  const fileInput = document.getElementById("qr-file");
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  let stream = null, running = false, decoderPromise = null;

  const say = (msg, isError) => {
    status.textContent = msg;
    status.classList.toggle("text-danger", !!isError);
    status.hidden = !msg;
  };

  // Where a scanned text should take the visitor. Only ever navigates within this site.
  function target(text) {
    const num = /GNR-\d{4}-\d{4,}/i.exec(text || "");
    if (num) return "/verify/" + num[0].toUpperCase() + "/";
    const uuid = /\/verify\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\/?/i.exec(text || "");
    if (uuid) return "/verify/" + uuid[1].toLowerCase() + "/";
    return null;
  }

  function loadScript(src) {
    return new Promise((ok, fail) => {
      const s = document.createElement("script");
      s.src = src; s.onload = ok; s.onerror = () => fail(new Error("load"));
      document.head.appendChild(s);
    });
  }

  // Returns async (source, w, h) => text|null, where source is a video or image bitmap.
  function getDecoder() {
    if (decoderPromise) return decoderPromise;
    decoderPromise = (async () => {
      if ("BarcodeDetector" in window) {
        try {
          const formats = await window.BarcodeDetector.getSupportedFormats();
          if (formats.includes("qr_code")) {
            const det = new window.BarcodeDetector({ formats: ["qr_code"] });
            return async (src) => { const r = await det.detect(src); return r.length ? r[0].rawValue : null; };
          }
        } catch (e) { /* fall back to jsQR */ }
      }
      if (!window.jsQR) await loadScript(jsqrUrl);
      return async (src, w, h) => {
        canvas.width = w; canvas.height = h;
        ctx.drawImage(src, 0, 0, w, h);
        const img = ctx.getImageData(0, 0, w, h);
        const r = window.jsQR(img.data, w, h, { inversionAttempts: "dontInvert" });
        return r ? r.data : null;
      };
    })();
    decoderPromise.catch(() => { decoderPromise = null; });
    return decoderPromise;
  }

  function found(text) {
    const url = target(text);
    if (url) {
      say("Certificate found, opening the details…");
      stop();
      window.location.href = url;
      return true;
    }
    say("That QR code is not a GNR certificate. Try again or type the certificate number.", true);
    return false;
  }

  function stop() {
    running = false;
    if (stream) stream.getTracks().forEach((t) => t.stop());
    stream = null;
    video.srcObject = null;
    panel.hidden = true;
    startBtn.hidden = false;
  }

  async function start() {
    say("");
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      say("This browser can't open the camera here. Use “Upload a photo” or type the number.", true);
      return;
    }
    let decode;
    try {
      decode = await getDecoder();
    } catch (e) {
      say("The scanner could not load. Check your connection, or type the number.", true);
      return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" } }, audio: false });
    } catch (e) {
      const denied = e && (e.name === "NotAllowedError" || e.name === "SecurityError");
      say(denied ? "Camera permission was blocked. Allow the camera for this site, or use “Upload a photo”."
                 : "No camera was found. Use “Upload a photo” or type the number.", true);
      return;
    }
    video.srcObject = stream;
    panel.hidden = false;
    startBtn.hidden = true;
    say("Point the camera at the QR code on the certificate.");
    await video.play().catch(() => {});
    running = true;
    let lastBad = "";
    const tick = async () => {
      if (!running) return;
      if (video.readyState >= 2 && video.videoWidth) {
        const scale = Math.min(1, 800 / Math.max(video.videoWidth, video.videoHeight));
        try {
          const text = await decode(video, Math.round(video.videoWidth * scale), Math.round(video.videoHeight * scale));
          if (text && text !== lastBad) {
            if (found(text)) return;
            lastBad = text;
          }
        } catch (e) { /* frame not ready yet */ }
      }
      setTimeout(() => requestAnimationFrame(tick), 150);
    };
    requestAnimationFrame(tick);
  }

  async function fromFile(file) {
    if (!file) return;
    say("Reading the photo…");
    try {
      const decode = await getDecoder();
      const bmp = await createImageBitmap(file);
      const scale = Math.min(1, 1600 / Math.max(bmp.width, bmp.height));
      const text = await decode(bmp, Math.round(bmp.width * scale), Math.round(bmp.height * scale));
      if (!text) say("No QR code found in that photo. Take a closer, sharper photo of the QR code.", true);
      else found(text);
    } catch (e) {
      say("Could not read that photo. Try another one, or type the number.", true);
    } finally {
      fileInput.value = "";
    }
  }

  startBtn.addEventListener("click", start);
  stopBtn.addEventListener("click", () => { stop(); say(""); });
  fileInput.addEventListener("change", () => fromFile(fileInput.files[0]));
  window.addEventListener("pagehide", stop);
  if (window.location.hash === "#scan") start();
})();
