const heroVideo = document.querySelector(".hero-video");
const video = heroVideo.querySelector("video");
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

/** Avvia il video muto oppure mostra la foto se è attivo il movimento ridotto. */
function updateHeroPlayback() {
  if (reducedMotion.matches) {
    video.pause();
    heroVideo.classList.remove("is-playing");
    return;
  }

  if (!video.hasAttribute("src")) video.src = video.dataset.src;
  video.play().catch(() => heroVideo.classList.remove("is-playing"));
}

video.addEventListener("playing", () => {
  if (!reducedMotion.matches) heroVideo.classList.add("is-playing");
});
video.addEventListener("error", () => heroVideo.classList.remove("is-playing"));

window.addEventListener("load", () => {
  updateHeroPlayback();
  reducedMotion.addEventListener("change", updateHeroPlayback);
}, { once: true });
