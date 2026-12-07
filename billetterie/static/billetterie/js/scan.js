// Page de scan : caméra (html5-qrcode), validation serveur, résultat plein écran.
(function () {
  "use strict";
  const racine = document.getElementById("scan");
  const urlValider = racine.dataset.urlValider;
  const urlCompteur = racine.dataset.urlCompteur;
  const csrf = document.querySelector('meta[name="csrf-token"]').content;

  const ecran = document.getElementById("resultat");
  const titre = document.getElementById("resultat-titre");
  const nom = document.getElementById("resultat-nom");
  const detail = document.getElementById("resultat-detail");
  const entrees = document.getElementById("entrees");
  const etatCamera = document.getElementById("etat-camera");
  const champ = document.getElementById("code-saisi");

  const DUREE_AFFICHAGE_MS = { valide: 2500, refuse: 4000 };
  let occupe = false;       // une validation ou un résultat est en cours d'affichage
  let minuterie = null;
  let lecteur = null;

  // ---------- Affichage du résultat ----------
  function afficher(classe, t, n, d) {
    ecran.className = "resultat visible " + classe;
    titre.textContent = t;
    nom.textContent = n || "";
    detail.textContent = d || "";
    if (navigator.vibrate) navigator.vibrate(classe === "valide" ? 120 : [200, 100, 200]);
    clearTimeout(minuterie);
    minuterie = setTimeout(fermer, classe === "valide" ? DUREE_AFFICHAGE_MS.valide : DUREE_AFFICHAGE_MS.refuse);
  }

  function fermer() {
    clearTimeout(minuterie);
    ecran.className = "resultat";
    occupe = false;
    if (lecteur && lecteur.getState && lecteur.getState() === Html5QrcodeScannerState.PAUSED) {
      try { lecteur.resume(); } catch (_) { /* rien */ }
    }
  }
  ecran.addEventListener("click", fermer);

  // ---------- Validation côté serveur ----------
  async function valider(code) {
    if (occupe || !code) return;
    occupe = true;
    if (lecteur) { try { lecteur.pause(true); } catch (_) { /* rien */ } }

    const controleur = new AbortController();
    const delai = setTimeout(() => controleur.abort(), 8000);
    try {
      const corps = new URLSearchParams({ code: code });
      const r = await fetch(urlValider, {
        method: "POST",
        headers: { "X-CSRFToken": csrf, "Content-Type": "application/x-www-form-urlencoded" },
        body: corps,
        credentials: "same-origin",
        signal: controleur.signal,
      });
      if (r.status === 403 || r.redirected) {
        afficher("erreur-reseau", "Session expirée", "", "Reconnectez-vous (rechargez la page).");
        return;
      }
      if (!r.ok) throw new Error("HTTP " + r.status);
      const e = await r.json();
      entrees.textContent = e.entrees;
      afficher(e.statut === "valide" ? "valide" : "refuse", e.titre, e.nom, e.detail);
    } catch (_) {
      afficher("erreur-reseau", "Pas de réponse", "", "Réseau indisponible : réessayez, ou utilisez la liste de secours.");
    } finally {
      clearTimeout(delai);
    }
  }

  // ---------- Saisie manuelle ----------
  document.getElementById("saisie").addEventListener("submit", function (ev) {
    ev.preventDefault();
    const code = champ.value.trim();
    if (code) {
      champ.value = "";
      champ.blur();
      valider(code);
    }
  });

  // ---------- Caméra ----------
  function demarrerCamera() {
    if (!window.isSecureContext) {
      etatCamera.textContent = "La caméra exige une connexion HTTPS. Utilisez la saisie manuelle.";
      return;
    }
    if (typeof Html5Qrcode === "undefined") {
      etatCamera.textContent = "Lecteur QR indisponible. Utilisez la saisie manuelle.";
      return;
    }
    lecteur = new Html5Qrcode("lecteur", { formatsToSupport: [Html5QrcodeSupportedFormats.QR_CODE], verbose: false });
    const config = {
      fps: 10,
      qrbox: (l, h) => { const c = Math.floor(Math.min(l, h) * 0.75); return { width: c, height: c }; },
      aspectRatio: 1.0,
    };
    lecteur.start({ facingMode: "environment" }, config, (texte) => valider(texte), () => {})
      .then(() => { etatCamera.textContent = "Visez le QR code du billet."; })
      .catch(() => {
        etatCamera.textContent = "Caméra inaccessible : autorisez-la dans le navigateur, ou utilisez la saisie manuelle.";
      });
  }

  // ---------- Compteur partagé entre téléphones ----------
  async function rafraichirCompteur() {
    try {
      const r = await fetch(urlCompteur, { credentials: "same-origin" });
      if (r.ok) entrees.textContent = (await r.json()).entrees;
    } catch (_) { /* hors ligne : on réessaie plus tard */ }
  }
  setInterval(rafraichirCompteur, 10000);

  // Empêche la mise en veille de l'écran quand c'est possible.
  if ("wakeLock" in navigator) {
    const garderEveille = () => navigator.wakeLock.request("screen").catch(() => {});
    garderEveille();
    document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") garderEveille(); });
  }

  demarrerCamera();
})();
