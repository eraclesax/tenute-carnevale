const editorialObserver = new IntersectionObserver((entries, observer) => {
  for (const { isIntersecting, target } of entries) {
    if (isIntersecting) {
      target.querySelector(".editorial").classList.remove("awaiting-entry");
      observer.unobserve(target);
    }
  }
}, { threshold: 0.12 });

for (const band of document.querySelectorAll(".home-band")) {
  band.querySelector(".editorial").classList.add("awaiting-entry");
  editorialObserver.observe(band);
}
