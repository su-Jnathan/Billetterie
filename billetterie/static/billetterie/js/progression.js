// Barre de progression de l'envoi : interroge le serveur toutes les 2 s pendant un envoi.
(function () {
  const zone = document.getElementById("envoi-serie");
  if (!zone) return;
  const url = zone.dataset.url;
  let enCours = zone.dataset.enCours === "1";

  const $ = (id) => document.getElementById(id);

  function afficher(e) {
    $("barre").style.width = e.pourcentage + "%";
    $("etat-message").textContent = e.message || "Aucun envoi lancé.";
    $("etat-detail").textContent = e.total
      ? `${e.envoyes} / ${e.total} envoyé(s)` + (e.echecs ? `, ${e.echecs} échec(s)` : "") + ` · mis à jour à ${e.maj}`
      : "";
    $("nb-a-envoyer").textContent = e.a_envoyer;
    $("nb-envoyes").textContent = e.envoyes;
    $("nb-rejetes").textContent = e.rejetes;
    $("nb-quota").textContent = e.quota_restant;
    $("bouton-lancer").disabled = e.en_cours || e.a_envoyer === 0;
    $("bouton-arreter").hidden = !e.en_cours;
  }

  async function interroger() {
    try {
      const r = await fetch(url, { headers: { Accept: "application/json" }, credentials: "same-origin" });
      if (r.ok) {
        const e = await r.json();
        afficher(e);
        enCours = e.en_cours;
      }
    } catch (_) { /* réseau indisponible : on réessaie au prochain tour */ }
    setTimeout(interroger, enCours ? 2000 : 15000);
  }

  setTimeout(interroger, enCours ? 1000 : 15000);
})();
