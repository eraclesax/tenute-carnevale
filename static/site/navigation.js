const menuToggle = document.querySelector("#menu-toggle");
const primaryNav = document.querySelector("#primary-nav");
const headerSearch = document.querySelector(".header-search");
const searchToggle = headerSearch.querySelector("summary");
const searchField = headerSearch.querySelector("input");

/** Mostra o nasconde la navigazione in base al booleano ricevuto. */
function setMenuExpanded(expanded) {
  menuToggle.setAttribute("aria-expanded", String(expanded));
}

menuToggle.hidden = false;
menuToggle.addEventListener("click", () => {
  const opening = menuToggle.getAttribute("aria-expanded") !== "true";
  if (opening) headerSearch.open = false;
  setMenuExpanded(opening);
});

headerSearch.addEventListener("toggle", () => {
  if (headerSearch.open) {
    setMenuExpanded(false);
    searchField.focus();
  }
});

document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  if (headerSearch.open) {
    headerSearch.open = false;
    searchToggle.focus();
  } else if (menuToggle.getAttribute("aria-expanded") === "true") {
    setMenuExpanded(false);
    if (primaryNav.contains(document.activeElement)) menuToggle.focus();
  }
});
