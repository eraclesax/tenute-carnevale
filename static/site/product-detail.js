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

for (const button of document.querySelectorAll("[data-quantity-step]")) {
  button.hidden = false;
  button.addEventListener("click", () => {
    const input = button.form.elements.quantity;
    if (!Number.isFinite(input.valueAsNumber)) input.value = input.min;
    if (button.dataset.quantityStep === "1") input.stepUp();
    else input.stepDown();
  });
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
