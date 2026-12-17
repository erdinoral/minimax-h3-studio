(() => {
  const banner = document.getElementById("sponsor-banner");
  if (!banner) return;
  const text = banner.querySelector("span");
  const defaults = ["Diamond204a", "Corey", "Jürgen", "Robert Schock", "John Carstarphen"];
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  let names = defaults;
  let supportTurn = false;
  let updateNotice = null;

  function statusLabel(turkish) {
    if (!updateNotice || typeof updateNotice.update_available !== "boolean") return "";
    if (updateNotice.update_available) {
      return turkish
        ? (updateNotice.label_tr || "Güncelleme var")
        : (updateNotice.label_en || "Update available");
    }
    return turkish ? "Studio güncel" : "Studio is up to date";
  }

  function credit(label, className) {
    const node = document.createElement("span");
    if (className) node.className = className;
    node.textContent = label;
    return node;
  }

  function show() {
    if (document.hidden || !banner.clientWidth) {
      setTimeout(show, 1000);
      return;
    }
    const turkish = window.h3Lang?.() === "tr";
    banner.classList.remove("is-showing");
    const bits = [];
    const status = statusLabel(turkish);
    if (status) {
      bits.push(credit(status, updateNotice.update_available ? "sponsor-update-notice" : "sponsor-update-current"));
      banner.classList.toggle("has-update-notice", updateNotice.update_available === true);
    } else {
      banner.classList.remove("has-update-notice");
    }
    if (supportTurn) {
      bits.push(credit(
        turkish ? "Buy Me a Coffee üzerinden destek olun" : "Support us on Buy Me a Coffee"
      ));
    } else {
      for (const name of names) {
        bits.push(credit(turkish ? `${name} · Teşekkürler` : `${name} · Thank you`));
      }
    }
    text.replaceChildren(...bits);
    const duration = reducedMotion.matches ? 7000 :
      Math.max(6000, Math.round((banner.clientWidth + text.scrollWidth) / 104 * 1000));
    banner.style.setProperty("--sponsor-travel", banner.clientWidth + "px");
    banner.style.setProperty("--sponsor-duration", duration + "ms");
    banner.classList.add("is-showing");
    supportTurn = !supportTurn;
    setTimeout(show, duration + 250);
  }

  document.addEventListener("h3-donors", event => {
    names = [...new Set([...defaults, ...(event.detail?.names || [])])];
    const update = event.detail?.update;
    if (update && typeof update.update_available === "boolean") updateNotice = update;
  });

  let updateReady = false;
  async function loadUpdateNotice() {
    try {
      const data = await fetch("/api/studio-update").then((r) => (r.ok ? r.json() : null));
      if (data && typeof data.update_available === "boolean") updateNotice = data;
    } catch {
      /* offline or older Studio without the endpoint */
    }
    updateReady = true;
  }

  void loadUpdateNotice();
  const waitStarted = Date.now();
  (function start() {
    if (!updateReady && Date.now() - waitStarted < 2500) {
      setTimeout(start, 200);
      return;
    }
    show();
  })();
})();
