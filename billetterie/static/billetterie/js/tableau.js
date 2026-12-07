// Tableau de bord du gérant : graphiques SVG dessinés à partir de la vue JSON (aucune bibliothèque externe).
(function () {
  "use strict";
  const racine = document.getElementById("tableau-bord");
  if (!racine) return;
  const url = racine.dataset.url;
  const NS = "http://www.w3.org/2000/svg";
  const RAFRAICHIR_MS = 30000;
  const COULEURS = { envoye: "#9f2640", a_envoyer: "#a66a00", rejete: "#00829b" }; // palette validée (CVD, contraste)
  const SURFACE = "#f5f1ea";

  let donnees = JSON.parse(document.getElementById("donnees-initiales").textContent);

  function el(nom, attributs, parent) {
    const n = document.createElementNS(NS, nom);
    for (const [k, v] of Object.entries(attributs || {})) n.setAttribute(k, v);
    if (parent) parent.appendChild(n);
    return n;
  }
  const fmt = (n) => new Intl.NumberFormat("fr-FR").format(n);

  // Pas « rond » pour l'axe vertical : 1, 2, 5 × 10^n
  function pasArrondi(max, lignes) {
    const brut = Math.max(1, max) / lignes;
    const puissance = Math.pow(10, Math.floor(Math.log10(brut)));
    const r = brut / puissance;
    return (r <= 1 ? 1 : r <= 2 ? 2 : r <= 5 ? 5 : 10) * puissance;
  }

  // ---------------------------------------------------------------- courbe pleine
  function dessinerCourbe(courbe) {
    const zone = document.getElementById("zone-courbe");
    const bulle = document.getElementById("bulle-courbe");
    zone.innerHTML = "";
    document.getElementById("titre-courbe").textContent = courbe.titre;
    zone.setAttribute("aria-label", courbe.titre);

    const L = Math.max(280, zone.clientWidth), H = 260;
    const m = { haut: 18, droite: 12, bas: 28, gauche: 36 };
    const l = L - m.gauche - m.droite, h = H - m.haut - m.bas;
    const pts = courbe.points;
    const max = Math.max(...pts.map((p) => p.valeur), 0);
    const pas = pasArrondi(max, 4);
    const haut = Math.max(pas * 4, pas * Math.ceil(max / pas));
    const x = (i) => m.gauche + (pts.length === 1 ? l / 2 : (i * l) / (pts.length - 1));
    const y = (v) => m.haut + h - (v / haut) * h;

    const svg = el("svg", { viewBox: `0 0 ${L} ${H}`, width: "100%", height: H }, zone);
    const defs = el("defs", {}, svg);
    const grad = el("linearGradient", { id: "remplissage", x1: 0, y1: 0, x2: 0, y2: 1 }, defs);
    el("stop", { offset: "0%", "stop-color": "#6e1020", "stop-opacity": 0.55 }, grad);
    el("stop", { offset: "100%", "stop-color": "#6e1020", "stop-opacity": 0.04 }, grad);

    // Grille et axe vertical (discrets)
    for (let v = 0; v <= haut; v += pas) {
      el("line", { x1: m.gauche, x2: L - m.droite, y1: y(v), y2: y(v), class: "grille-ligne" }, svg);
      const t = el("text", { x: m.gauche - 8, y: y(v) + 4, "text-anchor": "end", class: "axe-texte" }, svg);
      t.textContent = fmt(v);
    }
    // Étiquettes horizontales : une sur deux si serré
    const saut = l / pts.length < 34 ? 2 : 1;
    pts.forEach((p, i) => {
      if (i % saut) return;
      const t = el("text", { x: x(i), y: H - 8, "text-anchor": "middle", class: "axe-texte" }, svg);
      t.textContent = p.etiquette;
    });

    // Courbe lissée (Catmull-Rom → Bézier), bornée pour ne pas passer sous zéro
    const c = pts.map((p, i) => [x(i), y(p.valeur)]);
    let d = `M${c[0][0]},${c[0][1]}`;
    for (let i = 0; i < c.length - 1; i++) {
      const p0 = c[i - 1] || c[i], p1 = c[i], p2 = c[i + 1], p3 = c[i + 2] || p2;
      const borne = (v) => Math.min(v, m.haut + h);
      d += ` C${p1[0] + (p2[0] - p0[0]) / 6},${borne(p1[1] + (p2[1] - p0[1]) / 6)} ` +
           `${p2[0] - (p3[0] - p1[0]) / 6},${borne(p2[1] - (p3[1] - p1[1]) / 6)} ${p2[0]},${p2[1]}`;
    }
    el("path", { d: `${d} L${c[c.length - 1][0]},${y(0)} L${c[0][0]},${y(0)} Z`, fill: "url(#remplissage)" }, svg);
    el("path", { d, fill: "none", stroke: "#6e1020", "stroke-width": 2, "stroke-linejoin": "round" }, svg);

    // Étiquette directe sur le maximum uniquement
    if (max > 0) {
      const iMax = pts.findIndex((p) => p.valeur === max);
      el("circle", { cx: x(iMax), cy: y(max), r: 4, fill: "#6e1020", stroke: SURFACE, "stroke-width": 2 }, svg);
      const t = el("text", { x: x(iMax), y: y(max) - 10, "text-anchor": "middle", class: "valeur-max" }, svg);
      t.textContent = `${fmt(max)} max`;
    } else {
      const t = el("text", { x: m.gauche + l / 2, y: m.haut + h / 2, "text-anchor": "middle", class: "axe-texte" }, svg);
      t.textContent = courbe.mode === "entrees" ? "Aucune entrée pour l'instant" : "Aucun billet envoyé sur la période";
    }

    // Survol : réticule + point + info-bulle (zone de détection plus large que la courbe)
    const reticule = el("line", { y1: m.haut, y2: m.haut + h, class: "reticule", visibility: "hidden" }, svg);
    const point = el("circle", { r: 5, fill: "#6e1020", stroke: SURFACE, "stroke-width": 2, visibility: "hidden" }, svg);
    const capteur = el("rect", { x: m.gauche, y: 0, width: l, height: H, fill: "transparent" }, svg);
    function survol(ev) {
      const r = svg.getBoundingClientRect();
      const px = ((ev.clientX - r.left) / r.width) * L;
      const i = Math.max(0, Math.min(pts.length - 1, Math.round(((px - m.gauche) / l) * (pts.length - 1))));
      reticule.setAttribute("x1", x(i)); reticule.setAttribute("x2", x(i)); reticule.setAttribute("visibility", "visible");
      point.setAttribute("cx", x(i)); point.setAttribute("cy", y(pts[i].valeur)); point.setAttribute("visibility", "visible");
      bulle.innerHTML = `<strong>${pts[i].etiquette}</strong><br>${fmt(pts[i].valeur)} ${courbe.unite}`;
      bulle.hidden = false;
      const zr = zone.getBoundingClientRect();
      bulle.style.left = `${Math.min(zr.width - 130, Math.max(0, (x(i) / L) * zr.width - 60))}px`;
      bulle.style.top = `${zone.offsetTop + (y(pts[i].valeur) / H) * zr.height - 64}px`;
    }
    function cacher() { reticule.setAttribute("visibility", "hidden"); point.setAttribute("visibility", "hidden"); bulle.hidden = true; }
    capteur.addEventListener("pointermove", survol);
    capteur.addEventListener("pointerleave", cacher);

    // Vue tableau
    document.getElementById("table-courbe").innerHTML = pts
      .map((p) => `<tr><td>${p.etiquette}</td><td class="num">${fmt(p.valeur)}</td></tr>`).join("");
  }

  // ---------------------------------------------------------------- anneau
  function dessinerAnneau(rep) {
    const zone = document.getElementById("anneau");
    const bulle = document.getElementById("bulle-anneau");
    zone.innerHTML = "";
    const T = 200, R = 78, E = 24, C = 2 * Math.PI * R;
    const svg = el("svg", { viewBox: `0 0 ${T} ${T}`, width: T, height: T }, zone);
    el("circle", { cx: T / 2, cy: T / 2, r: R, fill: "none", stroke: "#e6ddd0", "stroke-width": E }, svg);

    const segments = rep.segments.filter((s) => s.valeur > 0);
    const ecart = segments.length > 1 ? 2 : 0; // 2 px de fond entre deux segments
    let depart = 0;
    segments.forEach((s) => {
      const long = (s.valeur / rep.total) * C;
      const arc = el("circle", {
        cx: T / 2, cy: T / 2, r: R, fill: "none", stroke: COULEURS[s.cle], "stroke-width": E,
        "stroke-dasharray": `${Math.max(0, long - ecart)} ${C}`, "stroke-dashoffset": -depart,
        transform: `rotate(-90 ${T / 2} ${T / 2})`, class: "segment", tabindex: 0,
        "aria-label": `${s.libelle} : ${s.valeur}`,
      }, svg);
      const montrer = () => {
        const pc = Math.round((100 * s.valeur) / rep.total);
        bulle.innerHTML = `<strong>${s.libelle}</strong><br>${fmt(s.valeur)} billet(s) · ${pc} %`;
        bulle.hidden = false;
      };
      arc.addEventListener("pointerenter", montrer);
      arc.addEventListener("focus", montrer);
      arc.addEventListener("pointerleave", () => { bulle.hidden = true; });
      arc.addEventListener("blur", () => { bulle.hidden = true; });
      depart += long;
    });

    const t1 = el("text", { x: T / 2, y: T / 2 - 6, "text-anchor": "middle", class: "anneau-libelle" }, svg);
    t1.textContent = "Total";
    const t2 = el("text", { x: T / 2, y: T / 2 + 22, "text-anchor": "middle", class: "anneau-total" }, svg);
    t2.textContent = fmt(rep.total);

    rep.segments.forEach((s) => {
      const li = document.querySelector(`#legende-anneau [data-segment="${s.cle}"] strong`);
      if (li) li.textContent = fmt(s.valeur);
    });
  }

  // ---------------------------------------------------------------- compteurs et barres
  function majTextes(d) {
    document.querySelectorAll("[data-compteur]").forEach((n) => { n.textContent = fmt(d.compteurs[n.dataset.compteur]); });
    d.barres.forEach((b) => {
      const li = document.querySelector(`[data-barre="${b.cle}"]`);
      if (!li) return;
      li.querySelector(".barre-tete strong").textContent = `${b.valeur} %`;
      li.querySelector(".barre-remplie").style.width = `${b.valeur}%`;
      li.querySelector(".barre-piste").setAttribute("aria-valuenow", b.valeur);
      li.querySelector(".barre-detail").textContent = b.detail;
    });
  }

  function toutDessiner() {
    dessinerCourbe(donnees.courbe);
    dessinerAnneau(donnees.repartition);
    majTextes(donnees);
  }

  async function rafraichir() {
    try {
      const r = await fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } });
      if (r.ok) { donnees = await r.json(); toutDessiner(); }
    } catch (_) { /* hors ligne : on garde l'affichage actuel */ }
  }

  toutDessiner();
  let minuterie;
  window.addEventListener("resize", () => { clearTimeout(minuterie); minuterie = setTimeout(() => dessinerCourbe(donnees.courbe), 150); });
  setInterval(rafraichir, RAFRAICHIR_MS);
})();
