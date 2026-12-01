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
  } else if (primaryNav.querySelector(".nav-group[open]")) {
    for (const group of primaryNav.querySelectorAll(".nav-group[open]")) {
      group.open = false;
      if (group.contains(document.activeElement)) group.querySelector("summary").focus();
    }
  } else if (menuToggle.getAttribute("aria-expanded") === "true") {
    setMenuExpanded(false);
    if (primaryNav.contains(document.activeElement)) menuToggle.focus();
  }
});

const desktopNavigation = window.matchMedia("(min-width: 69rem) and (hover: hover)");

for (const group of primaryNav.querySelectorAll(".nav-group")) {
  group.addEventListener("pointerenter", (event) => {
    if (desktopNavigation.matches && event.pointerType === "mouse") group.open = true;
  });
  group.addEventListener("pointerleave", (event) => {
    if (desktopNavigation.matches && event.pointerType === "mouse" && !group.contains(document.activeElement)) {
      group.open = false;
    }
  });
  group.addEventListener("focusout", (event) => {
    if (desktopNavigation.matches && !group.contains(event.relatedTarget) && !group.matches(":hover")) {
      group.open = false;
    }
  });
}
