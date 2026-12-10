const slideTrack = document.querySelector(".product-slides");
const thumbnails = [...document.querySelectorAll(".product-thumbnails a")];
const productMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

if (slideTrack && thumbnails.length) {
  slideTrack.addEventListener("scroll", () => {
    const current = Math.round(slideTrack.scrollLeft / slideTrack.clientWidth);
    const active = thumbnails[current];
    if (!active || active.hasAttribute("aria-current")) return;
    for (const thumbnail of thumbnails) thumbnail.removeAttribute("aria-current");
    active.setAttribute("aria-current", "true");
    const strip = active.parentElement;
    if (active.offsetLeft < strip.scrollLeft || active.offsetLeft + active.offsetWidth > strip.scrollLeft + strip.clientWidth) {
      strip.scrollLeft = active.offsetLeft;
    }
  });

  for (const [index, thumbnail] of thumbnails.entries()) {
    thumbnail.addEventListener("click", (event) => {
      event.preventDefault();
      slideTrack.scrollTo({ left: index * slideTrack.clientWidth, behavior: productMotion.matches ? "instant" : "smooth" });
    });
  }
}

const photoZoomPointer = window.matchMedia("(any-hover: hover) and (any-pointer: fine)");
for (const frame of document.querySelectorAll(".product-photo-zoom")) {
  frame.addEventListener("pointermove", (event) => {
    if (!photoZoomPointer.matches || event.pointerType !== "mouse") return;
    const bounds = frame.getBoundingClientRect();
    frame.style.setProperty("--photo-zoom-x", `${100 * (event.clientX - bounds.left) / bounds.width}%`);
    frame.style.setProperty("--photo-zoom-y", `${100 * (event.clientY - bounds.top) / bounds.height}%`);
    frame.classList.add("is-zoomed");
  });
  frame.addEventListener("pointerleave", () => frame.classList.remove("is-zoomed"));
  frame.addEventListener("pointercancel", () => frame.classList.remove("is-zoomed"));
}

for (const button of document.querySelectorAll("[data-quantity-step]")) {
  button.hidden = false;
  button.addEventListener("click", () => {
    const input = button.form.elements.quantity;
    if (!Number.isFinite(input.valueAsNumber)) input.value = input.min;
    if (button.dataset.quantityStep === "1") input.stepUp();
    else input.stepDown();
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

const promotionTiers = document.querySelector("[data-promotion-tiers]");
if (promotionTiers) {
  const quantityInput = document.querySelector(".product-add input[name='quantity']");
  const tiers = [...promotionTiers.querySelectorAll("[data-minimum]")];
  const unitPrice = Math.round(Number(promotionTiers.dataset.unitPrice) * 100);
  const originalPrice = promotionTiers.querySelector("[data-original-price]");
  const originalTotal = promotionTiers.querySelector("[data-original-total]");
  const discountedTotal = promotionTiers.querySelector("[data-discounted-total]");
  const money = new Intl.NumberFormat(document.documentElement.lang, { style: "currency", currency: "EUR" });

  /** Mostra lo sconto migliore maturato e la prima soglia ancora da raggiungere. */
  function updateProductPromotion() {
    const quantity = quantityInput.validity.valid && Number.isInteger(quantityInput.valueAsNumber)
      ? quantityInput.valueAsNumber : 0;
    const gross = unitPrice * quantity;
    let reached;
    let next;
    let bestDiscount = 0;
    for (const tier of tiers) {
      if (Date.parse(tier.dataset.endsAt) <= Date.now()) continue;
      if (quantity < Number(tier.dataset.minimum)) {
        next ??= tier;
        continue;
      }
      const value = Math.round(Number(tier.dataset.discountValue) * 100);
      const discount = Math.min(gross, tier.dataset.discountType === "percent"
        ? Math.floor(gross / 10000) * value + Math.floor(((gross % 10000) * value + 5000) / 10000) : value);
      if (discount > bestDiscount) {
        bestDiscount = discount;
        reached = tier;
      }
    }
    for (const tier of tiers) {
      tier.hidden = tier !== reached && tier !== next;
      tier.classList.toggle("promotion-tier-reached", tier === reached);
      tier.querySelector("[data-tier-reached]").hidden = tier !== reached;
      tier.querySelector("[data-tier-next]").hidden = tier !== next || !reached;
    }
    originalPrice.hidden = Boolean(reached);
    originalTotal.hidden = discountedTotal.hidden = !reached;
    if (reached) {
      const original = money.format(gross / 100);
      const discounted = money.format((gross - bestDiscount) / 100);
      if (originalTotal.textContent !== original) originalTotal.textContent = original;
      if (discountedTotal.textContent !== discounted) discountedTotal.textContent = discounted;
    }
  }

  quantityInput.addEventListener("input", updateProductPromotion);
  updateProductPromotion();
  window.setInterval(updateProductPromotion, 1000);
}

const tabs = document.querySelector(".product-tabs");
const tabList = tabs.querySelector(".product-tab-list");
const links = [...tabList.querySelectorAll("a")];
const panels = links.map((link) => document.getElementById(link.hash.slice(1)));
tabList.setAttribute("role", "tablist");
const desktopTabs = window.matchMedia("(min-width: 46rem)");

/** Allinea l’orientamento accessibile alla disposizione delle schede. */
function updateTabOrientation() {
  tabList.setAttribute("aria-orientation", desktopTabs.matches ? "horizontal" : "vertical");
}

updateTabOrientation();
desktopTabs.addEventListener("change", updateTabOrientation);

/** Mostra il pannello indicato dall’indice e sincronizza gli stati accessibili. */
function selectProductTab(selected) {
  for (const [index, link] of links.entries()) {
    const active = index === selected;
    link.setAttribute("aria-selected", String(active));
    link.tabIndex = active ? 0 : -1;
    panels[index].hidden = !active;
  }
}

for (const [index, link] of links.entries()) {
  const panel = panels[index];
  link.id = `tab-${panel.id}`;
  link.setAttribute("role", "tab");
  link.setAttribute("aria-controls", panel.id);
  panel.setAttribute("role", "tabpanel");
  panel.setAttribute("aria-labelledby", link.id);
  panel.tabIndex = 0;
  link.addEventListener("click", (event) => {
    event.preventDefault();
    selectProductTab(index);
  });
  link.addEventListener("keydown", (event) => {
    const next = {
      [desktopTabs.matches ? "ArrowLeft" : "ArrowUp"]: (index + links.length - 1) % links.length,
      " ": index,
      [desktopTabs.matches ? "ArrowRight" : "ArrowDown"]: (index + 1) % links.length,
      Home: 0,
      End: links.length - 1,
    }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    selectProductTab(next);
    links[next].focus();
  });
}
const initialPanel = tabs.dataset.active || window.location.hash.slice(1);
selectProductTab(Math.max(0, panels.findIndex((panel) => panel.id === initialPanel)));
