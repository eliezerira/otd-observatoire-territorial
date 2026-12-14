/* Observatoire territorial dynamique : comportement des pages.
   Deux modes, selon <body data-mode> :
   - "tableau" : HTMX recharge #contenu quand le territoire ou les thèmes changent ;
     ce script (ré)initialise les cartes et graphiques, gère la recherche et l'export.
   - "rapport" : page imprimable ; les cartes sont figées en images une fois dessinées,
     puis window.otdPret passe à true (signal attendu par otd/export_pdf.py). */

(function () {
  "use strict";

  const FOND_DE_CARTE = "https://tiles.openfreemap.org/styles/positron";
  const OR = "#D4A72C";
  const COULEUR_FLUX = "#E8590C";
  const RAPPORT = document.body.dataset.mode === "rapport";
  const cartes = new Map();      // élément .carte -> { map, donnees }
  const graphiques = new Set();  // instances ECharts

  const fmt = (v, dec) =>
    Number(v).toLocaleString("fr-FR", { minimumFractionDigits: dec, maximumFractionDigits: dec });
  const delai = (ms) => new Promise((ok) => setTimeout(ok, ms));

  /* ---------- Cartes ---------- */

  function emprise(geojson) {
    let [xmin, ymin, xmax, ymax] = [Infinity, Infinity, -Infinity, -Infinity];
    const parcourir = (c) => {
      if (typeof c[0] === "number") {
        xmin = Math.min(xmin, c[0]); ymin = Math.min(ymin, c[1]);
        xmax = Math.max(xmax, c[0]); ymax = Math.max(ymax, c[1]);
      } else c.forEach(parcourir);
    };
    (geojson.features || [geojson]).forEach((f) => parcourir(f.geometry.coordinates));
    return [[xmin, ymin], [xmax, ymax]];
  }

  function premiereCoucheTexte(map) {
    const couche = map.getStyle().layers.find((l) => l.type === "symbol");
    return couche ? couche.id : undefined;
  }

  /** Charge les icônes SVG des équipements présents, dessinées en 3x pour rester nettes à l'impression. */
  function chargerIcones(map, equipements) {
    const noms = new Set(equipements ? equipements.features.map((f) => f.properties.icone) : []);
    return Promise.all([...noms].map(async (nom) => {
      const img = new Image();
      img.src = `/static/icones/${nom}.svg`;
      try { await img.decode(); } catch { return; } // sans icône, le point coloré reste visible
      const toile = document.createElement("canvas");
      toile.width = toile.height = 120;
      const ctx = toile.getContext("2d");
      ctx.drawImage(img, 0, 0, 120, 120);
      if (!map.hasImage(nom)) map.addImage(nom, ctx.getImageData(0, 0, 120, 120), { pixelRatio: 3 });
    }));
  }

  /** Crée la carte d'un indicateur. La promesse est résolue quand les aplats sont ajoutés
      (et, en mode rapport, quand la carte est entièrement dessinée puis figée en image). */
  function initCarte(el) {
    const map = new maplibregl.Map({
      container: el,
      style: FOND_DE_CARTE,
      center: [-1.55, 47.22],
      zoom: 9,
      interactive: !RAPPORT,
      attributionControl: RAPPORT ? false : { compact: true },
      cooperativeGestures: !RAPPORT,
      fadeDuration: RAPPORT ? 0 : 300,
      preserveDrawingBuffer: true, // nécessaire pour l'export en image
    });
    if (!RAPPORT) map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    const etat = { map, donnees: null };
    cartes.set(el, etat);

    const url = `/api/carte/${el.dataset.code}?territoire=${encodeURIComponent(el.dataset.territoire)}`;
    // "style.load" et non "load" : les aplats s'affichent sans attendre les tuiles du fond de carte
    return Promise.all([fetch(url).then((r) => r.json()), new Promise((ok) => map.once("style.load", ok))])
      .then(async ([donnees]) => {
        if (!cartes.has(el)) return; // carte retirée entre-temps
        await chargerIcones(map, donnees.equipements);
        if (!cartes.has(el)) return;
        etat.donnees = donnees;
        ajouterCouches(map, donnees);
        remplirLegende(el, donnees.legende);
        map.fitBounds(emprise(donnees), { padding: 24, duration: 0 });
        if (RAPPORT) return figerEnImage(el, map);
        brancherInfobulle(el, map);
        const commune = document.getElementById("recherche-commune").value;
        if (commune) zoomerSurCommune(commune, [etat]);
      });
  }

  function ajouterCouches(map, donnees) {
    const couleurs = donnees.legende.couleurs;
    const avant = premiereCoucheTexte(map);
    map.addSource("indicateur", { type: "geojson", data: donnees });
    map.addLayer({
      id: "aplat", type: "fill", source: "indicateur",
      // classe 0..4 -> couleur de la palette (step : expression typée couleur)
      paint: {
        "fill-color": ["step", ["get", "classe"], couleurs[0], ...couleurs.slice(1).flatMap((c, i) => [i + 1, c])],
        "fill-opacity": 0.78,
      },
    }, avant);
    map.addLayer({
      id: "contours", type: "line", source: "indicateur",
      paint: { "line-color": "#FFFFFF", "line-width": 1 },
    }, avant);
    map.addLayer({
      id: "selection", type: "line", source: "indicateur", filter: ["==", ["get", "insee"], ""],
      paint: { "line-color": OR, "line-width": 3 },
    }, avant);
    if (donnees.flux) {
      map.addSource("flux", { type: "geojson", data: donnees.flux });
      const trait = { "line-cap": "round", "line-sort-key": ["get", "total"] };
      map.addLayer({
        id: "flux-lisere", type: "line", source: "flux", layout: trait,
        paint: { "line-color": "#FFFFFF", "line-opacity": 0.7, "line-width": ["+", ["get", "largeur"], 1.6] },
      }, avant);
      map.addLayer({
        id: "flux", type: "line", source: "flux", layout: trait,
        paint: { "line-color": COULEUR_FLUX, "line-width": ["get", "largeur"] },
      }, avant);
    }
    if (donnees.equipements) {
      map.addSource("equipements", { type: "geojson", data: donnees.equipements });
      // Tous les équipements en petits points colorés, puis les icônes là où il y a la place :
      // en zoomant, chaque point finit par afficher la sienne.
      map.addLayer({
        id: "equipements", type: "circle", source: "equipements",
        paint: {
          "circle-color": ["get", "couleur"], "circle-stroke-color": "#FFFFFF", "circle-stroke-width": 0.8,
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, 2.2, 13, 4.5],
        },
      });
      map.addLayer({
        id: "equipements-icones", type: "symbol", source: "equipements",
        layout: {
          "icon-image": ["get", "icone"],
          "icon-size": ["interpolate", ["linear"], ["zoom"], 9, 0.5, 12, 0.65, 15, 0.9],
          "icon-padding": ["interpolate", ["linear"], ["zoom"], 9, 5, 13, 1, 16, 0],
          "icon-allow-overlap": ["step", ["zoom"], false, 16, true],
          "symbol-sort-key": ["-", 0, ["get", "nb"]], // les adresses les plus équipées d'abord
        },
      });
    }
  }

  function remplirLegende(el, { min, max }) {
    const bloc = el.closest(".bloc-carte");
    const dec = Number(el.dataset.decimales);
    bloc.querySelector(".legende-min").textContent = `${fmt(min, dec)} ${el.dataset.unite}`;
    bloc.querySelector(".legende-max").textContent = `${fmt(max, dec)} ${el.dataset.unite}`;
  }

  function brancherInfobulle(el, map) {
    const dec = Number(el.dataset.decimales);
    const bulle = new maplibregl.Popup({ closeButton: false, closeOnClick: false });
    map.on("mousemove", "aplat", (e) => {
      if (map.getLayer("equipements")) {
        const point = map.queryRenderedFeatures(e.point, { layers: ["equipements-icones", "equipements"] })[0];
        if (point) {
          const { type, nb, detail } = point.properties;
          bulle.setLngLat(e.lngLat).setHTML(`<strong>${type}</strong>${detail || (nb > 1 ? `${nb} à cette adresse` : "")}`).addTo(map);
          return;
        }
      }
      if (map.getLayer("flux")) {
        // tolérance de 3 px : les lignes fines seraient sinon difficiles à viser
        const { x, y } = e.point;
        const ligne = map.queryRenderedFeatures([[x - 3, y - 3], [x + 3, y + 3]], { layers: ["flux"] })[0];
        if (ligne) {
          const { a, b, ab, ba } = ligne.properties;
          bulle.setLngLat(e.lngLat).setHTML(
            `<strong>${a} – ${b}</strong>${a} → ${b} : ${fmt(ab, 0)} actifs<br>${b} → ${a} : ${fmt(ba, 0)} actifs`).addTo(map);
          return;
        }
      }
      const p = e.features[0].properties;
      map.getCanvas().style.cursor = "pointer";
      bulle.setLngLat(e.lngLat).setHTML(`<strong>${p.nom}</strong>${fmt(p.valeur, dec)} ${el.dataset.unite}`).addTo(map);
    });
    map.on("mouseleave", "aplat", () => { map.getCanvas().style.cursor = ""; bulle.remove(); });
  }

  /** Mode rapport : attend que tout soit dessiné (20 s max), puis remplace la carte par une image. */
  async function figerEnImage(el, map) {
    await Promise.race([new Promise((ok) => map.once("idle", ok)), delai(20000)]);
    const img = new Image();
    img.src = map.getCanvas().toDataURL("image/png");
    img.alt = el.dataset.titre;
    img.className = "carte-image";
    await img.decode().catch(() => {});
    map.remove();
    el.replaceWith(img);
  }

  function zoomerSurCommune(nom, cibles = [...cartes.values()]) {
    cibles.forEach(({ map, donnees }) => {
      if (!donnees) return;
      const f = donnees.features.find((x) => x.properties.nom.toLowerCase() === nom.trim().toLowerCase());
      if (f) {
        map.setFilter("selection", ["==", ["get", "insee"], f.properties.insee]);
        map.fitBounds(emprise(f), { padding: 40, maxZoom: 13 });
      } else {
        map.setFilter("selection", ["==", ["get", "insee"], ""]);
        map.fitBounds(emprise(donnees), { padding: 24 });
      }
    });
  }

  /* ---------- Graphiques ---------- */

  function initGraphique(el) {
    const serie = JSON.parse(el.dataset.serie);
    const dec = Number(el.dataset.decimales);
    const unite = el.dataset.unite;
    const evolution = el.dataset.type === "evolution";
    const chart = echarts.init(el, null, { renderer: "svg" });
    chart.setOption({
      animation: !RAPPORT,
      grid: { left: 4, right: 4, top: 8, bottom: 20, containLabel: true },
      tooltip: {
        trigger: "axis", axisPointer: { type: "shadow" },
        valueFormatter: (v) => `${fmt(v, dec)} ${unite}`,
      },
      xAxis: {
        type: "category", data: serie.map((p) => p.libelle),
        axisTick: { show: false }, axisLine: { lineStyle: { color: "#C7D1DE" } },
        axisLabel: {
          color: "#4A5A70", fontSize: 10, fontFamily: "Instrument Sans",
          ...(evolution ? {} : { interval: 0, width: 62, overflow: "break" }),
        },
      },
      yAxis: {
        // évolution : l'axe démarre sous le minimum de la série ; répartition : à zéro
        type: "value", splitNumber: 3,
        min: evolution ? (e) => Math.max(0, e.min - (e.max - e.min) * 0.4) : 0,
        splitLine: { lineStyle: { color: "#EEF3F9" } },
        axisLabel: { color: "#4A5A70", fontSize: 10, fontFamily: "Instrument Sans", formatter: (v) => fmt(v, dec) },
      },
      series: [{
        type: "bar", barCategoryGap: "25%",
        data: serie.map((p, i) => ({
          value: p.valeur,
          itemStyle: { color: !evolution ? "#6F96D4" : i === serie.length - 1 ? OR : "#B3C8EA", borderRadius: [4, 4, 0, 0] },
        })),
      }],
    });
    graphiques.add(chart);
  }

  /* ---------- Cycle de vie ---------- */

  function initialiser(racine) {
    racine.querySelectorAll(".graphique").forEach(initGraphique);
    return Promise.all([...racine.querySelectorAll(".carte")].map(initCarte));
  }

  function detruire() {
    cartes.forEach(({ map }) => map.remove());
    cartes.clear();
    graphiques.forEach((c) => c.dispose());
    graphiques.clear();
  }

  /* ---------- Tableau de bord : filtres ---------- */

  function rafraichir() {
    htmx.trigger(document.getElementById("filtres"), "otd-refresh");
  }

  function parametresSelection() {
    const form = document.getElementById("filtres");
    const params = new URLSearchParams();
    params.set("territoire", form.querySelector('[name="territoire"]').value);
    const axes = [...form.querySelectorAll('input[name="axe"]:checked')].map((c) => c.value);
    (axes.length ? axes : [""]).forEach((a) => params.append("axe", a));
    return params;
  }

  function brancherFiltres() {
    const form = document.getElementById("filtres");
    form.addEventListener("change", (e) => {
      if (e.target.name === "axe") rafraichir();
      if (e.target.name === "territoire") {
        document.getElementById("recherche-commune").value = "";
        rafraichir();
      }
    });
    document.getElementById("tout-effacer").addEventListener("click", () => {
      form.querySelectorAll('input[name="axe"]').forEach((c) => (c.checked = false));
      rafraichir();
    });
    form.addEventListener("click", (e) => {
      const retirer = e.target.closest("[data-retirer]");
      if (retirer) {
        const c = form.querySelector(`input[name="axe"][value="${retirer.dataset.retirer}"]`);
        if (c) c.checked = false;
        rafraichir();
      }
      if (e.target.closest("#exporter")) exporter();
    });
    document.getElementById("recherche-commune").addEventListener("change", (e) => zoomerSurCommune(e.target.value));
  }

  /* ---------- Tableau de bord : export ---------- */

  function telecharger(url, nom) {
    const a = document.createElement("a");
    a.href = url; a.download = nom;
    document.body.appendChild(a); a.click(); a.remove();
  }

  async function exporterPDF() {
    // Mode navigateur (Vercel) : la page /rapport s'ouvre et lance l'impression.
    if (document.body.dataset.pdfMode === "navigateur") {
      window.open(`/rapport?${parametresSelection()}&imprimer=1`, "_blank");
      return;
    }
    const bouton = document.getElementById("exporter");
    const libelle = bouton.lastChild.textContent;
    bouton.disabled = true;
    bouton.lastChild.textContent = "Génération du dossier…";
    try {
      const reponse = await fetch(`/api/export.pdf?${parametresSelection()}`);
      if (!reponse.ok) throw new Error(await reponse.text());
      const nom = (reponse.headers.get("Content-Disposition") || "").match(/filename="([^"]+)"/);
      const url = URL.createObjectURL(await reponse.blob());
      telecharger(url, nom ? nom[1] : "otd.pdf");
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    } catch (err) {
      console.error(err);
      alert("La génération du dossier PDF a échoué. Réessaie dans un instant.");
    } finally {
      bouton.disabled = false;
      bouton.lastChild.textContent = libelle;
    }
  }

  function exporterPNG() {
    const date = new Date().toLocaleDateString("fr-FR");
    cartes.forEach(({ map }, el) => {
      const source = map.getCanvas();
      const ratio = window.devicePixelRatio || 1;
      const [l, h] = [source.width, source.height];
      const marge = Math.round(16 * ratio), haut = Math.round(64 * ratio), bas = Math.round(40 * ratio);
      const toile = document.createElement("canvas");
      toile.width = l + 2 * marge; toile.height = h + haut + bas;
      const ctx = toile.getContext("2d");
      ctx.fillStyle = "#FFFFFF"; ctx.fillRect(0, 0, toile.width, toile.height);
      ctx.fillStyle = "#0F1E33";
      ctx.font = `600 ${Math.round(18 * ratio)}px "Instrument Sans", sans-serif`;
      ctx.fillText(el.dataset.titre, marge, Math.round(30 * ratio));
      ctx.fillStyle = "#4A5A70";
      ctx.font = `${Math.round(12 * ratio)}px "Instrument Sans", sans-serif`;
      ctx.fillText(`${el.dataset.territoireNom} · maille commune · ${el.dataset.millesime}`, marge, Math.round(50 * ratio));
      ctx.drawImage(source, marge, haut);
      ctx.fillText(
        `Sources : ${el.dataset.sources} · ${el.dataset.reel === "1" ? "données réelles" : "valeurs fictives de démonstration"} · fond © OpenFreeMap, OpenStreetMap · généré le ${date}`,
        marge, haut + h + Math.round(26 * ratio));
      telecharger(toile.toDataURL("image/png"), `otd_${el.dataset.territoire}_${el.dataset.code}.png`);
    });
  }

  function exporter() {
    const format = document.getElementById("format-export").value;
    if (format === "pdf") return exporterPDF();
    if (format === "png") return exporterPNG();
    if (format === "csv") telecharger(`/api/export.csv?${parametresSelection()}`, "");
  }

  /* ---------- Démarrage ---------- */

  document.addEventListener("DOMContentLoaded", () => {
    if (RAPPORT) {
      initialiser(document).finally(() => {
        window.otdPret = true;
        if (document.body.dataset.imprimer) setTimeout(() => window.print(), 300);
      });
      return;
    }
    brancherFiltres();
    initialiser(document.getElementById("contenu"));
    document.body.addEventListener("htmx:beforeSwap", (e) => { if (e.detail.target.id === "contenu") detruire(); });
    document.body.addEventListener("htmx:afterSettle", (e) => { if (e.detail.target.id === "contenu") initialiser(e.detail.target); });
    window.addEventListener("resize", () => graphiques.forEach((c) => c.resize()));
  });
})();
