const editorialObserver = new IntersectionObserver((entries, observer) => {
  for (const { isIntersecting, target } of entries) {
    if (isIntersecting) {
      observer.unobserve(target);
      target.classList.replace("awaiting-entry", "entering");
    }
  }
}, { rootMargin: "0px 0px -160px 0px" });

// Osserva il contenuto, così il divisorio non fa partire l'ingresso in anticipo.
for (const editorial of document.querySelectorAll(".home-band > .editorial")) {
  editorial.classList.add("awaiting-entry");
  editorialObserver.observe(editorial);
}
