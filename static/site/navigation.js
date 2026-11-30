const menuToggle = document.querySelector("#menu-toggle");
const primaryNav = document.querySelector("#primary-nav");

/** Sincronizza lo stato del menu con la visibilità su schermi piccoli. */
function setMenuExpanded(expanded) {
  menuToggle.setAttribute("aria-expanded", String(expanded));
}

menuToggle.hidden = false;
menuToggle.addEventListener("click", () => {
  setMenuExpanded(menuToggle.getAttribute("aria-expanded") !== "true");
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && menuToggle.offsetWidth && menuToggle.getAttribute("aria-expanded") === "true") {
    setMenuExpanded(false);
    if (primaryNav.contains(document.activeElement)) menuToggle.focus();
  }
});
