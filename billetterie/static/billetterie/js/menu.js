// Menu burger : sous 1100 px, la barre latérale s'ouvre par-dessus le contenu.
(function () {
  const ouvrir = document.getElementById("ouvrir-menu");
  const fermer = document.getElementById("fermer-menu");
  const voile = document.getElementById("voile");
  if (!ouvrir) return;

  function basculer(ouvert) {
    document.body.classList.toggle("menu-ouvert", ouvert);
    ouvrir.setAttribute("aria-expanded", String(ouvert));
    voile.hidden = !ouvert;
    if (ouvert) fermer.focus(); else ouvrir.focus();
  }

  ouvrir.addEventListener("click", () => basculer(true));
  fermer.addEventListener("click", () => basculer(false));
  voile.addEventListener("click", () => basculer(false));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && document.body.classList.contains("menu-ouvert")) basculer(false);
  });
})();
