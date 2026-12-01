const galleryTrack = document.querySelector(".gallery-track");
const galleryToggle = document.querySelector(".gallery-toggle");
const galleryReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const pixelsPerSecond = 24;
let galleryFrame = null;
let previousTime = null;
let distance = 0;
let lastPosition = galleryTrack.scrollLeft;
let resumeAt = 0;
let touching = false;
let galleryVisible = false;
let galleryPaused = false;

/** Avanza lentamente in base al timestamp del frame, lasciando priorità allo scorrimento manuale. */
function moveGallery(now) {
  const position = galleryTrack.scrollLeft;
  if (position !== lastPosition) resumeAt = now + 2200;

  if (previousTime !== null && now >= resumeAt && !touching) {
    distance += Math.min(now - previousTime, 50) * pixelsPerSecond / 1000;
    const pixels = Math.floor(distance);
    if (pixels > 0) {
      const end = galleryTrack.scrollWidth - galleryTrack.clientWidth;
      galleryTrack.scrollLeft = position >= end - 1 ? 0 : position + pixels;
      distance -= pixels;
    }
  }

  lastPosition = galleryTrack.scrollLeft;
  previousTime = now;
  galleryFrame = requestAnimationFrame(moveGallery);
}

/** Avvia o ferma l'animazione in base alla visibilità e alle preferenze del visitatore. */
function updateGalleryMotion() {
  galleryToggle.hidden = galleryReducedMotion.matches;
  if (galleryVisible && !galleryPaused && !galleryReducedMotion.matches) {
    if (galleryFrame === null) galleryFrame = requestAnimationFrame(moveGallery);
  } else {
    cancelAnimationFrame(galleryFrame);
    galleryFrame = null;
    previousTime = null;
    distance = 0;
  }
}

galleryTrack.addEventListener("pointerdown", () => { touching = true; });
for (const event of ["pointerup", "pointercancel"]) {
  window.addEventListener(event, () => {
    if (touching) resumeAt = performance.now() + 2200;
    touching = false;
  });
}
galleryToggle.addEventListener("click", () => {
  galleryPaused = !galleryPaused;
  galleryToggle.setAttribute("aria-pressed", String(galleryPaused));
  galleryToggle.textContent = galleryPaused ? "▶" : "Ⅱ";
  updateGalleryMotion();
});
galleryReducedMotion.addEventListener("change", updateGalleryMotion);

new IntersectionObserver(([entry]) => {
  galleryVisible = entry.isIntersecting;
  updateGalleryMotion();
}).observe(galleryTrack);
