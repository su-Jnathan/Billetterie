(function () {
  "use strict";
  var stage = document.getElementById("stage");
  var $ = function (s) { return stage.querySelector(s); };
  var sc1 = $("#scene-enveloppe"), sc2 = $("#scene-lettre"), sc3 = $("#scene-billet");
  var w1 = sc1.querySelector(".world"), w2 = sc2.querySelector(".world"), w3 = sc3.querySelector(".world");
  var envTitre = $(".env-titre"), texte = $(".lettre-texte");
  var ferme = stage.querySelectorAll(".b-ferme"), motif = $(".b-ferme-motif");
  var couvCentre = $(".b-couv-centre"), plies = stage.querySelectorAll(".b-plie");
  var vExtG = $(".v-ext-g"), vExtD = $(".v-ext-d"), vCG = $(".v-centre-g"), vCD = $(".v-centre-d");
  var voile = $(".voile"), btnPasser = $("#btn-passer"), btnVue = $("#btn-vue"), btnRejouer = $("#btn-rejouer");
  couvCentre.style.backgroundImage = "url('" + stage.getAttribute("data-img") + "couverture.jpg')";

  // ---------- outils
  function clamp(x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
  function ss(x) { x = clamp(x); return x * x * (3 - 2 * x); }
  function ease(x) { x = clamp(x); return x * x * x * (x * (6 * x - 15) + 10); }
  function lerp(a, b, p) { return a + (b - a) * p; }
  function lerpCam(a, b, p) {
    return [lerp(a[0], b[0], p), lerp(a[1], b[1], p), Math.exp(lerp(Math.log(a[2]), Math.log(b[2]), p))];
  }
  var W, H, V;
  function measure() { W = stage.clientWidth; H = stage.clientHeight; V = H > W; }
  function place(el, cam) {
    var s = cam[2];
    el.style.transform = "translate3d(" + (W / 2 - cam[0] * s) + "px," + (H / 2 - cam[1] * s) + "px,0) scale(" + s + ")";
  }

  // ---------- caméras (coordonnées en pixels des images d'origine)
  function cov1() { return V ? Math.max(W / 1058, H / 1600) : H / 1600; }
  function cam1(t) {
    var c = cov1(), p;
    if (t < 4.6) { p = ss(t / 4.6); return [529, lerp(800, 770, p), c * lerp(1, 1.06, p)]; }
    p = ease((t - 4.6) / 1.4);
    return [lerp(529, 530, p), lerp(770, 1012, p), c * 1.06 * (1 + 3.2 * p)];
  }
  var K = 185 / 335;
  function fin2() { return V ? [638, 800, Math.max(H / 1600, W / 1277)] : [640, 545, Math.min(H / 772, W / 1290)]; }
  function cam2(t) {
    if (t < 6.0) return [655, 1150, cam1(t)[2] * K];
    var s0 = cam1(6.0)[2] * K;
    return lerpCam([655, 1150, s0], fin2(), ease((t - 6.0) / 2.8));
  }
  function vueBillet() { return [800, 302, V ? W * 0.94 / 1600 : Math.min(W * 0.9 / 1600, H * 0.62 / 605)]; }
  function vueQR() {
    // talon du billet (QR + nom), remonté pour laisser la place aux boutons
    var s = Math.min(W * 0.9 / 520, H * 0.6 / 470);
    return [1342, 318 + H * 0.09 / s, s];
  }
  function vueQRLarge() { var s = Math.min(H * 0.62 / 470, W * 0.5 / 520); return [1342, 318 + H * 0.08 / s, s]; }
  function vuePrincipale() { return V ? vueQR() : vueBillet(); }
  function vueAlt() { return V ? vueBillet() : vueQRLarge(); }
  function camT(t) {
    var a, b;
    if (V) { a = W / 470; b = W / 500; } else { a = H / 610; b = H / 640; }
    if (t < 16.0) return [858, 300, lerp(a, b, ss((t - 12.6) / 3.4))];
    if (t < 17.6) return lerpCam([858, 300, b], vueBillet(), ease((t - 16.0) / 1.6));
    if (t < 21.6 || !V) return vueBillet();
    return lerpCam(vueBillet(), vueQR(), ease((t - 21.6) / 1.6));
  }
  var FIN = function () { return V ? 23.4 : 21.4; };

  // ---------- rendu d'un instant t
  var BORD = [110, 16, 32], NUIT = [28, 4, 8];
  function render(t, camFinale) {
    voile.style.opacity = 1 - ss(t / 1.0);
    // scènes
    sc1.style.opacity = t < 6.1 ? 1 : 0;
    sc2.style.opacity = t < 5.3 ? 0 : t < 13.6 ? ss((t - 5.3) / 0.8) : 0;
    sc3.style.opacity = t < 12.6 ? 0 : ss((t - 12.6) / 1.0);
    if (t < 6.1) { place(w1, cam1(t)); envTitre.style.opacity = ss((t - 1.0) / 2.2); }
    if (t >= 5.3 && t < 13.6) {
      place(w2, cam2(t));
      var p = ss((t - 8.4) / 2.6);
      texte.style.setProperty("--p", (245 - 90 + p * (535 + 180)) + "px");
    }
    if (t >= 12.6) {
      var d = ss((t - 15.6) / 1.8);
      sc3.style.setProperty("--bg", "rgb(" + BORD.map(function (c, i) { return Math.round(lerp(c, NUIT[i], d)); }).join(",") + ")");
      place(w3, camFinale || camT(t));
      var pA = ease((t - 17.6) / 1.5), pB = ease((t - 19.4) / 1.7);
      var avantA = t < 17.6;
      for (var i = 0; i < ferme.length; i++) ferme[i].style.display = avantA ? "" : "none";
      motif.style.opacity = ss((t - 13.3) / 1.6);
      vExtG.style.display = vExtD.style.display = pA < 1 ? "" : "none";
      vExtG.style.transform = "rotateY(" + (-92 * pA) + "deg)";
      vExtD.style.transform = "rotateY(" + (92 * pA) + "deg)";
      vExtG.style.filter = vExtD.style.filter = "brightness(" + (1 - 0.5 * Math.sin(pA * Math.PI / 2)) + ")";
      couvCentre.style.display = pA < 1 ? "" : "none";
      couvCentre.style.opacity = 1 - ss((t - 17.6) / 1.5);
      vCG.style.display = vCD.style.display = pB < 1 ? "" : "none";
      vCG.style.transform = "rotateY(" + (-92 * pB) + "deg)";
      vCD.style.transform = "rotateY(" + (92 * pB) + "deg)";
      vCG.style.filter = vCD.style.filter = "brightness(" + (1 - 0.5 * Math.sin(pB * Math.PI / 2)) + ")";
      for (var j = 0; j < plies.length; j++) plies[j].style.opacity = 1 - pB;
    }
  }

  // ---------- lecture
  var t0 = 0, raf = 0, fini = false, vue = "principale", transVue = null;
  function finir() {
    fini = true; stage.classList.add("is-fini");
    btnVue.textContent = V ? "Voir le billet entier" : "Agrandir le QR code";
    vue = "principale";
  }
  function boucle(now) {
    var t = (now - t0) / 1000;
    if (t >= FIN()) { render(FIN(), vuePrincipale()); finir(); raf = 0; return; }
    render(t);
    raf = requestAnimationFrame(boucle);
  }
  function jouer() {
    fini = false; stage.classList.remove("is-fini");
    cancelAnimationFrame(raf); t0 = performance.now(); raf = requestAnimationFrame(boucle);
  }
  function allerFin() { cancelAnimationFrame(raf); raf = 0; render(FIN(), vuePrincipale()); voile.style.opacity = 0; finir(); }

  function basculerVue() {
    var de = vue === "principale" ? vuePrincipale() : vueAlt();
    vue = vue === "principale" ? "alt" : "principale";
    var vers = vue === "principale" ? vuePrincipale() : vueAlt();
    btnVue.textContent = vue === "principale"
      ? (V ? "Voir le billet entier" : "Agrandir le QR code")
      : (V ? "Voir le QR code" : "Voir le billet entier");
    var debut = performance.now();
    cancelAnimationFrame(transVue);
    (function pas(now) {
      var p = ease((now - debut) / 900);
      place(w3, lerpCam(de, vers, p));
      if (p < 1) transVue = requestAnimationFrame(pas);
    })(debut);
  }

  btnPasser.addEventListener("click", allerFin);
  btnRejouer.addEventListener("click", jouer);
  btnVue.addEventListener("click", basculerVue);
  window.addEventListener("resize", function () {
    measure();
    if (fini) { vue = "principale"; finir(); render(FIN(), vuePrincipale()); voile.style.opacity = 0; }
  });

  // ---------- démarrage après chargement des images
  measure();
  render(0);
  var imgs = Array.prototype.slice.call(stage.querySelectorAll("img"));
  var src = stage.getAttribute("data-img") + "couverture.jpg";
  var extra = new Image(); extra.src = src; imgs.push(extra);
  Promise.all(imgs.map(function (im) {
    return im.complete ? Promise.resolve() : new Promise(function (r) { im.onload = im.onerror = r; });
  })).then(function () {
    stage.classList.remove("is-loading");
    var reduit = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduit) allerFin(); else jouer();
  });
  // le timer reprend proprement si l'onglet était en arrière-plan
  document.addEventListener("visibilitychange", function () { if (document.hidden && raf && !fini) allerFin(); });
})();
