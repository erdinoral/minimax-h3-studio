(() => {
  const banner = document.getElementById("sponsor-banner");
  if (!banner) return;
  const text = banner.querySelector("span");
  const defaults = ["Diamond204a", "Corey", "Jürgen"];
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  let names = defaults;
  let supportTurn = false;
  let updateNotice = null;

  function updateLabel(turkish) {
    if (!updateNotice) return "";
    return turkish
      ? (updateNotice.label_tr || "Güncelleme var")
      : (updateNotice.label_en || "Update available");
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
    if (supportTurn) {
      bits.push(credit(
        turkish ? "Buy Me a Coffee üzerinden destek olun" : "Support us on Buy Me a Coffee"
      ));
    } else {
      for (const name of names) {
        bits.push(credit(turkish ? `${name} · Teşekkürler` : `${name} · Thank you`));
      }
    }
    // Last flowing item above the player when this install is behind.
    if (updateNotice?.update_available) {
      bits.push(credit(updateLabel(turkish), "sponsor-update-notice"));
      banner.classList.add("has-update-notice");
    } else {
      banner.classList.remove("has-update-notice");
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
    if (event.detail?.update?.update_available) {
      updateNotice = event.detail.update;
    }
  });

  async function loadUpdateNotice() {
    try {
      const data = await fetch("/api/studio-update").then((r) => (r.ok ? r.json() : null));
      if (data?.update_available) updateNotice = data;
    } catch {
      /* offline or older Studio without the endpoint */
    }
  }

  void loadUpdateNotice();
  setTimeout(show, 1000);
})();
