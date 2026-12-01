const galleryTrack = document.querySelector(".gallery-track");
const galleryPhotos = galleryTrack.querySelector(".gallery-photos");
const galleryReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const pixelsPerSecond = 24;
let galleryFrame = null;
let previousTime = null;
let fraction = 0;
let lastPosition = galleryTrack.scrollLeft;
let resumeAt = 0;
let heldPointer = null;
let mousePosition = 0;
let galleryVisible = false;

// Ripete solo le foto necessarie a coprire lo schermo durante il passaggio alla prima.
const loopPhotos = [...galleryPhotos.children].slice(0, 4).map((photo) => {
  const clone = photo.cloneNode();
  clone.setAttribute("aria-hidden", "true");
  return clone;
});
galleryPhotos.append(...loopPhotos);
let loopStart = loopPhotos[0].offsetLeft;
new ResizeObserver(() => { loopStart = loopPhotos[0].offsetLeft; }).observe(galleryPhotos);

/** Avanza alla velocità impostata usando il timestamp del frame e conserva i pixel frazionari. */
function moveGallery(now) {
  const position = galleryTrack.scrollLeft;
  if (position !== lastPosition) resumeAt = now + 140;

  if (heldPointer !== null || now < resumeAt) {
    fraction = 0;
    galleryPhotos.style.transform = "";
  } else if (previousTime !== null && loopStart > 0) {
    const nextPosition = (position + fraction + Math.min(now - previousTime, 50) * pixelsPerSecond / 1000) % loopStart;
    galleryTrack.scrollLeft = Math.floor(nextPosition);
    fraction = nextPosition - galleryTrack.scrollLeft;
    // scrollLeft viene arrotondato dal browser. Il residuo resta visibile via transform.
    galleryPhotos.style.transform = `translate3d(${-fraction}px, 0, 0)`;
  }

  lastPosition = galleryTrack.scrollLeft;
  previousTime = now;
  galleryFrame = requestAnimationFrame(moveGallery);
}

/** Avvia o ferma l'animazione in base alla visibilità e alla preferenza di movimento. */
function updateGalleryMotion() {
  if (galleryVisible && !galleryReducedMotion.matches) {
    if (galleryFrame === null) galleryFrame = requestAnimationFrame(moveGallery);
  } else {
    cancelAnimationFrame(galleryFrame);
    galleryFrame = null;
    previousTime = null;
    fraction = 0;
    galleryPhotos.style.transform = "";
  }
}

galleryTrack.addEventListener("pointerdown", (event) => {
  if (!event.isPrimary || event.button !== 0) return;
  heldPointer = event.pointerId;
  if (event.pointerType === "mouse") {
    mousePosition = event.clientX;
    galleryTrack.setPointerCapture(event.pointerId);
  }
});
galleryTrack.addEventListener("pointermove", (event) => {
  if (event.pointerId === heldPointer && event.pointerType === "mouse") {
    galleryTrack.scrollLeft += mousePosition - event.clientX;
    mousePosition = event.clientX;
  }
});
for (const event of ["pointerup", "pointercancel"]) {
  window.addEventListener(event, ({ pointerId }) => {
    if (pointerId === heldPointer) heldPointer = null;
  });
}
galleryReducedMotion.addEventListener("change", updateGalleryMotion);

new IntersectionObserver(([entry]) => {
  galleryVisible = entry.isIntersecting;
  updateGalleryMotion();
}).observe(galleryTrack);
