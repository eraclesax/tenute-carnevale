const heroVideo = document.querySelector(".hero-video");
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const videoId = "0BaCcUcnoLc";

/** Carica il player YouTube dopo il caricamento della pagina e avvia il video muto. */
function loadHeroVideo() {
  if (reducedMotion.matches) return;

  window.onYouTubeIframeAPIReady = () => {
    const player = new YT.Player("hero-player", {
      host: "https://www.youtube-nocookie.com",
      videoId,
      playerVars: {
        origin: window.location.origin,
        playsinline: 1,
        loop: 1,
        playlist: videoId,
        controls: 0,
        disablekb: 1,
        fs: 0,
      },
      events: {
        onReady({ target }) {
          target.getIframe().tabIndex = -1;
          target.mute();
          if (!reducedMotion.matches) target.playVideo();
        },
        onStateChange({ data }) {
          // Il caricamento dell'iframe può precedere di molto il primo fotogramma.
          if (data === YT.PlayerState.PLAYING) {
            heroVideo.classList.add("is-playing");
          }
        },
        onError() {
          heroVideo.classList.remove("is-playing");
        },
      },
    });

    reducedMotion.addEventListener("change", (event) => {
      if (event.matches && typeof player.pauseVideo === "function") player.pauseVideo();
    });
  };

  const api = document.createElement("script");
  api.src = "https://www.youtube.com/iframe_api";
  document.head.append(api);
}

window.addEventListener("load", loadHeroVideo, { once: true });
