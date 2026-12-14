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
  const BLEU_CERCLES = "#2F62B5";
  const FOND_CERCLES = "#EEF1F5";
  const MARGE = 18; // pixels entre le territoire et le bord de la carte
  const RAPPORT = document.body.dataset.mode === "rapport";
  const cartes = new Map();      // élément .carte -> { map, theme, geo, zoomInitial }
  const graphiques = new Set();  // instances ECharts

  const fmt = (v, dec) =>
    Number(v).toLocaleString("fr-FR", { minimumFractionDigits: dec, maximumFractionDigits: dec });
  const delai = (ms) => new Promise((ok) => setTimeout(ok, ms));

  /* ---------- Cartes ----------
     Une carte = les contours du territoire (chargés une fois) + les valeurs d'un indicateur.
     Le serveur décide de la représentation (aplats ou cercles) et des classes : voir otd/cartographie.py. */

  const contoursCharges = new Map(); // territoire -> promesse des géométries communes à toutes ses cartes

  function contours(territoire) {
    if (!contoursCharges.has(territoire)) {
      contoursCharges.set(territoire, fetch(`/api/contours/${encodeURIComponent(territoire)}`).then((r) => r.json()));
    }
    return contoursCharges.get(territoire);
  }

  const donneesCarte = (el) =>
    fetch(`/api/carte/${el.dataset.code}?territoire=${encodeURIComponent(el.dataset.territoire)}`).then((r) => {
      if (!r.ok) throw new Error(`Carte ${el.dataset.code} : ${r.status}`);
      return r.json();
    });

  function emprise(features) {
    let [xmin, ymin, xmax, ymax] = [Infinity, Infinity, -Infinity, -Infinity];
    const parcourir = (c) => {
      if (typeof c[0] === "number") {
        xmin = Math.min(xmin, c[0]); ymin = Math.min(ymin, c[1]);
        xmax = Math.max(xmax, c[0]); ymax = Math.max(ymax, c[1]);
      } else c.forEach(parcourir);
    };
    features.forEach((f) => parcourir(f.geometry.coordinates));
    return [[xmin, ymin], [xmax, ymax]];
  }

  /** Coefficient des cercles : surface proportionnelle à la valeur (rayon = k × √valeur), selon la taille de la
      carte. Une petite quantité (1 ou 2 équipements) garde un petit cercle, même si c'est le maximum. */
  const echelleCercles = (largeur, max) =>
    max ? Math.min(Math.max(17, Math.min(largeur * 0.05, 38)), 9 * Math.sqrt(max)) / Math.sqrt(max) : 0;

  /** Hachures des communes sans donnée : impossibles à confondre avec une classe claire. */
  function motifHachures() {
    const n = 16, pixels = new Uint8ClampedArray(n * n * 4);
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
      const trait = (x + y) % 8 < 2;
      pixels.set(trait ? [154, 165, 180, 255] : [245, 246, 248, 255], (y * n + x) * 4);
    }
    return new ImageData(pixels, n, n);
  }

  /** Charge les icônes SVG des équipements présents, dessinées en 3x pour rester nettes à l'impression. */
  function chargerIcones(map, equipements) {
    const noms = new Set(equipements ? equipements.features.map((f) => f.properties.icone) : []);
    return Promise.all([...noms].filter((nom) => !map.hasImage(nom)).map(async (nom) => {
      const img = new Image(120, 120);
      img.src = `/static/icones/${nom}.svg`;
      try { await img.decode(); } catch { return; } // icône illisible : le point coloré reste affiché
      const toile = document.createElement("canvas");
      toile.width = toile.height = 120;
      const ctx = toile.getContext("2d");
      ctx.drawImage(img, 0, 0, 120, 120);
      if (!map.hasImage(nom)) map.addImage(nom, ctx.getImageData(0, 0, 120, 120), { pixelRatio: 3 });
    }));
  }

  function creerMap(conteneur, options) {
    const map = new maplibregl.Map({
      container: conteneur, style: FOND_DE_CARTE, center: [-1.6, 47.6], zoom: 8,
      preserveDrawingBuffer: true, // nécessaire pour l'export en image
      dragRotate: false, pitchWithRotate: false, touchPitch: false, // le nord reste en haut
      ...options,
    });
    map.touchZoomRotate.disableRotation();
    map.keyboard.disableRotation();
    return map;
  }

  /** Allège le fond : ses noms de lieux feraient doublon avec ceux des communes. */
  function preparerFond(map) {
    map.getStyle().layers.forEach(({ id, type }) => {
      if (type === "symbol" && !/^highway-name|^water/.test(id)) map.setLayoutProperty(id, "visibility", "none");
    });
    if (!map.hasImage("hachures")) map.addImage("hachures", motifHachures(), { pixelRatio: 2 });
  }

  const COUCHES = ["aplat", "sans-donnee", "voile", "limites", "eau", "limite-metropole", "selection", "flux-lisere", "flux",
    "cercles", "equipements", "equipements-icones", "noms"];
  const SOURCES = ["communes", "centres", "voile", "limite", "flux", "equipements"];

  function retirerCouches(map) {
    COUCHES.forEach((c) => map.getLayer(c) && map.removeLayer(c));
    SOURCES.forEach((s) => map.getSource(s) && map.removeSource(s));
  }

  /** Dessine un indicateur : communes en aplats ou en cercles, habillage, flux et équipements.
      Renvoie le coefficient des cercles, dont la légende a besoin. */
  function dessiner(map, geo, donnees, largeur) {
    retirerCouches(map);
    const cercles = donnees.mode === "cercles";
    const communes = geo.features.map((f) => (
      { ...f, properties: { ...f.properties, ...donnees.communes[f.properties.insee] } }));
    const avant = map.getStyle().layers.find((l) => l.type === "symbol")?.id;
    const ajouter = (couche) => map.addLayer(couche, avant);
    const source = (nom, data) => map.addSource(nom, { type: "geojson", data });
    const objet = (geometry, properties = {}) => ({ type: "Feature", properties, geometry });

    source("communes", { type: "FeatureCollection", features: communes });
    source("centres", { type: "FeatureCollection", features: communes.map((f) =>
      objet({ type: "Point", coordinates: f.properties.centre }, f.properties)) });
    source("voile", objet({ type: "Polygon",
      coordinates: [[[-20, 35], [20, 35], [20, 60], [-20, 60], [-20, 35]], ...geo.limite] }));
    source("limite", objet({ type: "MultiLineString", coordinates: geo.limite }));

    ajouter({ id: "voile", type: "fill", source: "voile", paint: { "fill-color": "#F4F6F9", "fill-opacity": 0.6 } });
    ajouter({
      id: "aplat", type: "fill", source: "communes",
      paint: {
        "fill-color": cercles ? FOND_CERCLES : ["coalesce", ["get", "couleur"], "#F5F6F8"],
        // opaque à l'échelle de la métropole, pour que la couleur soit celle de la légende ; laisse voir les rues en zoomant
        "fill-opacity": ["interpolate", ["linear"], ["zoom"], 10.8, 0.96, 13, 0.6],
      },
    });
    ajouter({ id: "sans-donnee", type: "fill", source: "communes", filter: ["==", ["get", "valeur"], null],
      paint: { "fill-pattern": "hachures" } });
    const eau = map.getStyle().layers.find((l) => l.id === "water"); // Loire, Vilaine, Erdre : repères du territoire
    if (eau) ajouter({ id: "eau", type: "fill", source: eau.source, "source-layer": eau["source-layer"],
      paint: { "fill-color": "#CBDDE6" } });
    const fondClair = cercles || donnees.legende.classes.some((c) => c.couleur === "#FFFFFF");
    ajouter({ id: "limites", type: "line", source: "communes",
      paint: { "line-color": fondClair ? "#A9B4C3" : "#FFFFFF", "line-width": 1 } });
    ajouter({ id: "limite-metropole", type: "line", source: "limite", layout: { "line-join": "round" },
      paint: { "line-color": "#4A5A70", "line-width": 1.6 } });
    ajouter({ id: "selection", type: "line", source: "communes", filter: ["==", ["get", "insee"], ""],
      paint: { "line-color": OR, "line-width": 3 } });

    if (donnees.flux) {
      source("flux", donnees.flux);
      const trait = { "line-cap": "round", "line-sort-key": ["get", "total"] };
      ajouter({ id: "flux-lisere", type: "line", source: "flux", layout: trait,
        paint: { "line-color": "#FFFFFF", "line-opacity": 0.7, "line-width": ["+", ["get", "largeur"], 1.6] } });
      ajouter({ id: "flux", type: "line", source: "flux", layout: trait,
        paint: { "line-color": COULEUR_FLUX, "line-width": ["get", "largeur"] } });
    }
    const k = cercles ? echelleCercles(largeur, donnees.legende.max) : 0;
    const rayon = ["*", k, ["sqrt", ["coalesce", ["get", "valeur"], 0]]];
    if (cercles) {
      ajouter({
        id: "cercles", type: "circle", source: "centres", filter: [">", ["coalesce", ["get", "valeur"], 0], 0],
        layout: { "circle-sort-key": ["-", 0, ["get", "valeur"]] }, // les petits cercles par-dessus les grands
        paint: { "circle-radius": rayon, "circle-color": BLEU_CERCLES, "circle-opacity": 0.8,
          "circle-stroke-color": "#FFFFFF", "circle-stroke-width": 1 },
      });
    }
    if (donnees.equipements) {
      source("equipements", donnees.equipements);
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
    // Noms des communes, les plus peuplées d'abord ; sous le cercle quand il y en a un
    const corps = largeur < 420 ? 9.5 : 11;
    map.addLayer({
      id: "noms", type: "symbol", source: "centres",
      layout: {
        "text-field": ["get", "nom"], "text-font": ["Noto Sans Regular"], "text-size": corps, "text-max-width": 7,
        "text-line-height": 1.05, "text-padding": 3, "symbol-sort-key": ["-", 0, ["get", "population"]],
        ...(cercles ? { "text-anchor": "top", "text-offset": ["interpolate", ["linear"], rayon, 0, ["literal", [0, 0.15]], 100, ["literal", [0, 0.15 + 100 / corps]]] } : {}),
      },
      paint: { "text-color": "#0F1E33", "text-halo-color": "rgba(255,255,255,0.9)", "text-halo-width": 1.4 },
    });
    return k;
  }

  /* ---------- Légende, échelle ---------- */

  const intervalle = ({ min, max, libelle }, dec) =>
    libelle || (min === max ? fmt(min, dec) : `${fmt(min, dec)} ${min < 0 ? "à" : "–"} ${fmt(max, dec)}`);
  /** Pas de décimale dans la légende quand toutes les bornes sont entières. */
  const decimalesLegende = ({ classes = [] }, dec) =>
    (classes.every((c) => Number.isInteger(c.min) && Number.isInteger(c.max)) ? 0 : dec);
  const nbCommunes = (n) => `${n} commune${n > 1 ? "s" : ""}`;
  const texteRepere = (v, dec) => fmt(v, Number.isInteger(v) ? 0 : dec);

  /** Cercles emboîtés, posés sur la même base, avec leur valeur à droite. */
  function svgCercles({ reperes }, k, dec) {
    const grand = k * Math.sqrt(Math.max(...reperes));
    const hauteur = Math.max(2 * grand + 2, 13 * reperes.length);
    let precedent = -Infinity;
    const lignes = [...reperes].reverse().map((v) => {
      const rayon = k * Math.sqrt(v), sommet = hauteur - 1 - 2 * rayon;
      precedent = Math.max(sommet, precedent + 13, 5); // étiquettes écartées d'au moins 13 px
      return { v, rayon, sommet, y: precedent };
    });
    const droite = 2 * grand + 6;
    return `<svg class="legende-cercles" width="${droite + 52}" height="${Math.max(hauteur, precedent + 6)}" role="img" aria-label="Échelle des cercles">` +
      lignes.map(({ v, rayon, sommet, y }) =>
        `<circle cx="${grand + 1}" cy="${hauteur - 1 - rayon}" r="${rayon}" fill="${BLEU_CERCLES}" fill-opacity="0.16" stroke="${BLEU_CERCLES}"/>` +
        `<polyline points="${grand + 1},${sommet} ${droite},${y} ${droite + 6},${y}" fill="none" stroke="#8A98AB"/>` +
        `<text x="${droite + 10}" y="${y + 4}" font-size="11" fill="#4A5A70">${texteRepere(v, dec)}</text>`).join("") + "</svg>";
  }

  function remplirLegende(el, { mode, legende }, k) {
    const bloc = el.closest(".bloc-carte");
    const dec = mode === "cercles" ? Number(el.dataset.decimales) : decimalesLegende(legende, Number(el.dataset.decimales));
    const sansDonnee = legende.manquantes
      ? `<li title="${nbCommunes(legende.manquantes)}"><span class="nuance nd"></span>Donnée non disponible</li>` : "";
    const nulles = legende.nulles ? `<li>Sans cercle : valeur nulle (${nbCommunes(legende.nulles)})</li>` : "";
    bloc.querySelector(".legende").innerHTML = mode === "cercles"
      ? `${svgCercles(legende, k, dec)}<ul class="legende-notes">${nulles}${sansDonnee}</ul>`
      : `<ul class="legende-classes">${legende.classes.map((c) =>
        `<li title="${nbCommunes(c.nb)}"><span class="nuance" style="background:${c.couleur}"></span>${intervalle(c, dec)}</li>`).join("")}${sansDonnee}</ul>`;
    bloc.querySelector(".legende-methode").textContent = legende.methode;
  }

  /** Longueur ronde d'au plus 80 px à l'échelle courante de la carte. */
  function echelle(map) {
    const metresParPixel = 40075016.7 * Math.cos((map.getCenter().lat * Math.PI) / 180) / (512 * 2 ** map.getZoom());
    const vise = 80 * metresParPixel, puissance = 10 ** Math.floor(Math.log10(vise));
    const metres = [5, 2, 1].map((m) => m * puissance).find((m) => m <= vise);
    return { px: metres / metresParPixel, texte: metres >= 1000 ? `${fmt(metres / 1000, 0)} km` : `${fmt(metres, 0)} m` };
  }

  function majEchelle(el, map) {
    const { px, texte } = echelle(map);
    const barre = el.closest(".carte-cadre").querySelector(".carte-echelle");
    barre.style.width = `${px}px`;
    barre.firstElementChild.textContent = texte;
  }

  /* ---------- Cartes interactives ---------- */

  /** Crée la carte d'un indicateur. `etat.pret` est résolue quand elle est dessinée. */
  function initCarte(el) {
    if (cartes.has(el)) return;
    const map = creerMap(el, { attributionControl: { compact: true }, cooperativeGestures: true });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
    // attribution repliée sous son bouton « i » : dépliée, elle cacherait des communes (elle est aussi écrite sous les cartes)
    map.once("load", () => el.querySelector(".maplibregl-compact-show")?.classList.remove("maplibregl-compact-show"));
    const theme = el.closest(".theme");
    const etat = { map, theme, geo: null, zoomInitial: null };
    cartes.set(el, etat);
    // "style.load" et non "load" : les communes s'affichent sans attendre les tuiles du fond de carte
    etat.pret = Promise.all([contours(el.dataset.territoire), donneesCarte(el), new Promise((ok) => map.once("style.load", ok))])
      .then(async ([geo, donnees]) => {
        const presente = () => cartes.get(el) === etat; // faux si la carte a été retirée entre-temps
        if (!presente()) return;
        await chargerIcones(map, donnees.equipements);
        if (!presente()) return;
        preparerFond(map);
        remplirLegende(el, donnees, dessiner(map, geo, donnees, el.clientWidth));
        map.fitBounds(emprise(geo.features), { padding: MARGE, duration: 0 });
        etat.geo = geo;
        etat.zoomInitial = map.getZoom();
        brancherInfobulle(el, map, donnees);
        map.on("move", () => { majEchelle(el, map); synchroniser(etat); });
        majEchelle(el, map);
        const commune = document.getElementById("recherche-commune").value;
        if (vues.has(theme)) {
          appliquerVue(etat, vues.get(theme));
          surlignerCommune(etat, trouverCommune(geo, commune));
        } else if (commune) zoomerSurCommune(commune, [etat]);
      })
      .catch((err) => { if (cartes.get(el) === etat) console.error(err); });
  }

  function retirerCarte(el) {
    cartes.get(el)?.map.remove();
    cartes.delete(el);
  }

  /* Les cartes d'un même thème bougent ensemble : on compare le même endroit d'une carte à l'autre.
     `vues` garde la position par thème, en écart de zoom par rapport à la vue d'ensemble (les tailles diffèrent). */
  const vues = new Map();
  let enSynchro = false;

  function appliquerVue({ map, zoomInitial }, { centre, ecart }) {
    enSynchro = true;
    map.jumpTo({ center: centre, zoom: zoomInitial + ecart });
    enSynchro = false;
  }

  function synchroniser(origine) {
    if (enSynchro) return;
    const vue = { centre: origine.map.getCenter(), ecart: origine.map.getZoom() - origine.zoomInitial };
    vues.set(origine.theme, vue);
    cartes.forEach((e) => { if (e !== origine && e.theme === origine.theme && e.geo) appliquerVue(e, vue); });
  }

  /* Un navigateur ne garde qu'une quinzaine de cartes WebGL ouvertes : seules celles proches de l'écran existent. */
  const observateur = RAPPORT ? null : new IntersectionObserver((entrees) => entrees.forEach(({ target, isIntersecting }) =>
    (isIntersecting ? initCarte(target) : retirerCarte(target))), { rootMargin: "350px 0px" });

  function brancherInfobulle(el, map, donnees) {
    const bulle = new maplibregl.Popup({ closeButton: false, closeOnClick: false });
    const dec = Number(el.dataset.decimales);
    const connues = Object.values(donnees.communes).map((c) => c.valeur).filter((v) => v !== null);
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
      const { insee, nom } = e.features[0].properties;
      const { valeur } = donnees.communes[insee];
      map.getCanvas().style.cursor = "pointer";
      const rang = connues.filter((v) => v > valeur).length + 1;
      const texte = valeur === null ? "Donnée non disponible"
        : `${fmt(valeur, dec)} ${el.dataset.unite}<span class="bulle-rang">${rang === 1 ? "Valeur la plus élevée" : `${rang}e valeur la plus élevée`} sur ${nbCommunes(connues.length)}</span>`;
      bulle.setLngLat(e.lngLat).setHTML(`<strong>${nom}</strong>${texte}`).addTo(map);
    });
    map.on("mouseleave", "aplat", () => { map.getCanvas().style.cursor = ""; bulle.remove(); });
  }

  const trouverCommune = (geo, nom) =>
    geo.features.find((x) => x.properties.nom.toLowerCase() === nom.trim().toLowerCase());

  const surlignerCommune = ({ map }, f) =>
    map.setFilter("selection", ["==", ["get", "insee"], f ? f.properties.insee : ""]);

  /** Cadre la commune (ou tout le territoire) sur une carte par thème : les autres suivent. */
  function zoomerSurCommune(nom, cibles) {
    const themes = new Set();
    if (!cibles) vues.clear();
    (cibles || [...cartes.values()]).forEach((etat) => {
      if (!etat.geo) return;
      const f = trouverCommune(etat.geo, nom);
      surlignerCommune(etat, f);
      if (themes.has(etat.theme)) return;
      themes.add(etat.theme);
      etat.map.fitBounds(emprise(f ? [f] : etat.geo.features), f ? { padding: 40, maxZoom: 13 } : { padding: MARGE });
    });
  }

  /* ---------- Cartes en image : PDF et PNG ---------- */

  /** Une seule carte cachée dessine les images l'une après l'autre : rapide, et sans limite de nombre. */
  async function dessinerImages(elements, { taille, recevoir }) {
    if (!elements.length) return;
    const cadre = document.createElement("div");
    cadre.style.cssText = "position:fixed;left:-5000px;top:0;width:800px;height:500px";
    document.body.appendChild(cadre);
    const map = creerMap(cadre, { interactive: false, attributionControl: false, fadeDuration: 0, pixelRatio: 2 });
    try {
      await new Promise((ok) => map.once("style.load", ok));
      preparerFond(map);
      for (const el of elements) {
        const [geo, donnees] = await Promise.all([contours(el.dataset.territoire), donneesCarte(el)]);
        const [largeur, hauteur] = taille(el);
        Object.assign(cadre.style, { width: `${largeur}px`, height: `${hauteur}px` });
        map.resize();
        await chargerIcones(map, donnees.equipements);
        const k = dessiner(map, geo, donnees, largeur);
        map.fitBounds(emprise(geo.features), { padding: MARGE, duration: 0 });
        await Promise.race([new Promise((ok) => map.once("idle", ok)), delai(15000)]);
        await recevoir(el, map, donnees, k);
      }
    } finally {
      map.remove();
      cadre.remove();
    }
  }

  /** Mode rapport : chaque carte est remplacée par son image. */
  function figerCartes(racine) {
    return dessinerImages([...racine.querySelectorAll(".carte")], {
      taille: (el) => [el.clientWidth, el.clientHeight],
      recevoir: async (el, map, donnees, k) => {
        remplirLegende(el, donnees, k);
        majEchelle(el, map);
        const img = new Image();
        img.src = map.getCanvas().toDataURL("image/png");
        img.alt = el.dataset.titre;
        img.className = "carte-image";
        await img.decode().catch(() => {});
        el.replaceWith(img);
      },
    });
  }

  /* ---------- Choix des cartes d'un thème ---------- */

  function majCartes() {
    document.getElementById("nb-cartes").textContent = document.querySelectorAll(".bloc-carte").length;
    history.replaceState(null, "", `/?${parametresSelection()}`); // le lien partagé garde les cartes choisies
  }

  /** Clic sur un indicateur : ajoute sa carte si elle n'y est pas, l'amène à l'écran, et actualise le graphique. */
  async function montrerIndicateur(theme, code) {
    let bloc = theme.querySelector(`[data-carte="${code}"]`);
    const vignette = theme.querySelector(`[data-indicateur="${code}"]`);
    if (!bloc) {
      if (vignette.dataset.ajout) return; // double clic
      vignette.dataset.ajout = "1";
      try {
        const { territoire } = theme.querySelector(".carte").dataset;
        const reponse = await fetch(`/fragments/carte/${code}?territoire=${encodeURIComponent(territoire)}`);
        if (!reponse.ok || !theme.isConnected) return;
        theme.querySelector(".cartes-suite").insertAdjacentHTML("beforeend", await reponse.text());
      } finally {
        delete vignette.dataset.ajout;
      }
      bloc = theme.querySelector(`[data-carte="${code}"]`);
      vignette.setAttribute("aria-pressed", "true");
      observateur.observe(bloc.querySelector(".carte"));
      majCartes();
    }
    bloc.scrollIntoView({ behavior: "smooth", block: "nearest" });
    const { graphique, indicateur } = await donneesCarte(bloc.querySelector(".carte"));
    if (!theme.isConnected) return;
    const g = theme.querySelector(".graphique");
    const ancien = echarts.getInstanceByDom(g);
    graphiques.delete(ancien);
    ancien.dispose();
    theme.querySelector(".graphique-titre").textContent = graphique.titre;
    theme.querySelector(".graphique-indicateur").textContent = indicateur.titre;
    theme.querySelector(".graphique-date").textContent = indicateur.date;
    Object.assign(g.dataset, { type: graphique.type, serie: JSON.stringify(graphique.points),
      unite: graphique.unite, decimales: graphique.decimales });
    initGraphique(g);
  }

  function retirerIndicateur(bloc) {
    const el = bloc.querySelector(".carte");
    observateur.unobserve(el);
    retirerCarte(el);
    bloc.closest(".theme").querySelector(`[data-indicateur="${bloc.dataset.carte}"]`).setAttribute("aria-pressed", "false");
    bloc.remove();
    majCartes();
  }

  /* ---------- Graphiques ---------- */

  function initGraphique(el) {
    const serie = JSON.parse(el.dataset.serie);
    const dec = Number(el.dataset.decimales);
    const unite = el.dataset.unite;
    const evolution = el.dataset.type === "evolution";
    const chart = echarts.init(el, null, { renderer: "svg" });
    graphiques.add(chart);
    // au-delà de cinq barres, les libellés ne tiennent plus dessous : barres horizontales
    if (el.dataset.type === "classement" || (!evolution && serie.length > 5 && serie.some((p) => p.libelle.length > 6))) return chart.setOption(optionsClassement(serie, dec, unite));
    chart.setOption({
      animation: !RAPPORT,
      grid: { left: 10, right: 4, top: 8, bottom: 20, containLabel: true },
      tooltip: {
        trigger: "axis", axisPointer: { type: "shadow" },
        valueFormatter: (v) => `${fmt(v, dec)} ${unite}`,
      },
      xAxis: {
        type: "category", data: serie.map((p) => p.libelle),
        axisTick: { show: false }, axisLine: { lineStyle: { color: "#C7D1DE" } },
        axisLabel: {
          color: "#4A5A70", fontSize: 10, fontFamily: "Instrument Sans",
          // chaque étiquette tient dans la largeur de sa barre
          ...(evolution ? {} : { interval: 0, width: Math.floor((el.clientWidth - 44) / serie.length) - 4, overflow: "break" }),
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
  }

  /** Classement de communes ou répartition longue : barres horizontales, pour laisser la place aux noms. */
  function optionsClassement(serie, dec, unite) {
    return {
      animation: !RAPPORT,
      grid: { left: 12, right: 56, top: 4, bottom: 4, containLabel: true },
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, confine: true, valueFormatter: (v) => `${fmt(v, dec)} ${unite}` },
      xAxis: { type: "value", show: false, min: (e) => Math.min(0, e.min) },
      yAxis: {
        type: "category", inverse: true, data: serie.map((p) => p.libelle.replace(/^Saint(e?)-/, "St$1-")),
        axisTick: { show: false }, axisLine: { show: false },
        axisLabel: { color: "#4A5A70", fontSize: 11, fontFamily: "Instrument Sans", interval: 0, width: 140, overflow: "truncate" },
      },
      series: [{
        type: "bar", barCategoryGap: "30%", data: serie.map((p) => p.valeur),
        itemStyle: { color: "#6F96D4", borderRadius: [0, 4, 4, 0] },
        label: { show: true, position: "right", color: "#0F1E33", fontSize: 11, fontFamily: "Instrument Sans", formatter: (p) => fmt(p.value, dec) },
      }],
    };
  }

  /* ---------- Cycle de vie ---------- */

  function initialiser(racine) {
    racine.querySelectorAll(".graphique").forEach(initGraphique);
    if (RAPPORT) return figerCartes(racine);
    racine.querySelectorAll(".carte").forEach((el) => observateur.observe(el)); // créées à l'approche de l'écran
  }

  function detruire() {
    observateur.disconnect();
    [...cartes.keys()].forEach(retirerCarte);
    vues.clear();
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
    form.querySelectorAll('input[name="carte"]').forEach((c) => params.append("carte", c.value));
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
      const vignette = e.target.closest("[data-indicateur]");
      if (vignette) montrerIndicateur(vignette.closest(".theme"), vignette.dataset.indicateur);
      const fermer = e.target.closest("[data-retirer-carte]");
      if (fermer) retirerIndicateur(fermer.closest(".bloc-carte"));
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
    return avecAttente("Génération du dossier…", async () => {
      const reponse = await fetch(`/api/export.pdf?${parametresSelection()}`);
      if (!reponse.ok) throw new Error(await reponse.text());
      const nom = (reponse.headers.get("Content-Disposition") || "").match(/filename="([^"]+)"/);
      const url = URL.createObjectURL(await reponse.blob());
      telecharger(url, nom ? nom[1] : "otd.pdf");
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    });
  }

  /** Bloque le bouton et change son libellé pendant une génération. */
  async function avecAttente(message, tache) {
    const bouton = document.getElementById("exporter");
    const libelle = bouton.lastChild.textContent;
    bouton.disabled = true;
    bouton.lastChild.textContent = message;
    try {
      await tache();
    } catch (err) {
      console.error(err);
      alert("La génération a échoué. Réessaie dans un instant.");
    } finally {
      bouton.disabled = false;
      bouton.lastChild.textContent = libelle;
    }
  }

  /** Planche autonome : titre, carte, légende, échelle, nord et sources dans une seule image. */
  function planche(el, map, { mode, legende }, k) {
    const image = map.getCanvas(), r = 2; // dessinerImages travaille en 2x
    const [l, h] = [image.width / r, image.height / r];
    const dec = Number(el.dataset.decimales), bloc = el.closest(".bloc-carte");
    const icones = [...bloc.querySelectorAll(".legende-points:not(.legende-flux) li")];
    const flux = [...bloc.querySelectorAll(".legende-flux li")];
    const lignesIcones = Math.ceil(icones.length / 3);
    const marge = 18, haut = 58;
    const pied = (mode === "cercles" ? 158 : 98) + 24 * lignesIcones + (flux.length ? 22 : 0);
    const toile = document.createElement("canvas");
    toile.width = (l + 2 * marge) * r; toile.height = (h + haut + pied) * r;
    const ctx = toile.getContext("2d");
    ctx.scale(r, r);
    const texte = (t, x, y, taille = 12, couleur = "#4A5A70", graisse = 400) => {
      ctx.fillStyle = couleur; ctx.font = `${graisse} ${taille}px "Instrument Sans", sans-serif`; ctx.fillText(t, x, y);
    };
    ctx.fillStyle = "#FFFFFF"; ctx.fillRect(0, 0, toile.width, toile.height);
    texte(el.dataset.titre, marge, 28, 18, "#0F1E33", 600);
    texte(`${el.dataset.territoireNom} · maille commune · ${el.dataset.millesime}`, marge, 47);
    ctx.drawImage(image, marge, haut, l, h);

    // échelle et nord, posés sur la carte
    const { px, texte: longueur } = echelle(map);
    const [ex, ey] = [marge + 12, haut + h - 12];
    ctx.strokeStyle = "#0F1E33"; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.moveTo(ex, ey - 5); ctx.lineTo(ex, ey); ctx.lineTo(ex + px, ey); ctx.lineTo(ex + px, ey - 5); ctx.stroke();
    texte(longueur, ex + 4, ey - 6, 11, "#0F1E33");
    ctx.beginPath();
    [[0, -16], [5, 1], [0, -3], [-5, 1]].forEach(([x, y]) => ctx.lineTo(marge + 18 + x, haut + 26 + y));
    ctx.fillStyle = "#0F1E33"; ctx.fill();
    texte("N", marge + 14, haut + 40, 11, "#0F1E33", 600);

    // légende
    let y = haut + h + 22, x = marge;
    texte(`${bloc.querySelector(".legende-unite").textContent} · ${legende.methode}`, x, y);
    y += 10;
    const pave = (couleur, libelle) => {
      ctx.fillStyle = couleur; ctx.fillRect(x, y, 26, 13);
      ctx.strokeStyle = "#A9B4C3"; ctx.lineWidth = 0.7; ctx.strokeRect(x, y, 26, 13);
      texte(libelle, x + 32, y + 11);
      x += 48 + ctx.measureText(libelle).width;
    };
    if (mode === "cercles") {
      const base = y + 2 * k * Math.sqrt(legende.max); // cercles posés sur la même ligne
      [...legende.reperes].reverse().forEach((v) => {
        const rayon = k * Math.sqrt(v), libelle = texteRepere(v, dec);
        ctx.beginPath(); ctx.arc(x + rayon, base - rayon, rayon, 0, 7);
        ctx.fillStyle = BLEU_CERCLES; ctx.globalAlpha = 0.8; ctx.fill(); ctx.globalAlpha = 1;
        texte(libelle, x + 2 * rayon + 6, base - 1);
        x += 2 * rayon + 24 + ctx.measureText(libelle).width;
      });
      if (legende.nulles) texte(`Sans cercle : valeur nulle (${nbCommunes(legende.nulles)})`, x, base - 1);
      y += 82;
    } else {
      legende.classes.forEach((c) => pave(c.couleur, intervalle(c, decimalesLegende(legende, dec))));
      if (legende.manquantes) pave(ctx.createPattern(toileHachures(), "repeat"), "Donnée non disponible");
      y += 24;
    }
    icones.forEach((li, i) => {
      const [ix, iy] = [marge + (i % 3) * (l / 3), y + Math.floor(i / 3) * 24];
      ctx.drawImage(li.querySelector("img"), ix, iy, 20, 20);
      texte(li.textContent, ix + 26, iy + 14);
    });
    y += 24 * lignesIcones;
    x = marge;
    flux.forEach((li) => {
      const trait = li.querySelector(".trait-flux");
      if (trait) {
        const epaisseur = parseFloat(trait.style.height);
        ctx.fillStyle = COULEUR_FLUX; ctx.fillRect(x, y + 10 - epaisseur / 2, 30, epaisseur);
        x += 36;
      }
      texte(li.textContent, x, y + 14);
      x += 14 + ctx.measureText(li.textContent).width;
    });
    const date = new Date().toLocaleDateString("fr-FR"), fin = haut + h + pied;
    texte(`Sources : ${el.dataset.sources}${el.dataset.reel === "1" ? "" : " · valeurs fictives de démonstration"}`, marge, fin - 27, 10.5);
    texte(`Observatoire territorial dynamique · ${date} · fond © OpenFreeMap, © OpenStreetMap`, marge, fin - 12, 10.5);
    return toile;
  }

  function toileHachures() {
    const motif = motifHachures(), toile = document.createElement("canvas");
    toile.width = motif.width; toile.height = motif.height;
    toile.getContext("2d").putImageData(motif, 0, 0);
    return toile;
  }

  function exporterPNG() {
    return avecAttente("Dessin des cartes…", () => dessinerImages([...document.querySelectorAll(".carte")], {
      taille: () => [900, 600],
      recevoir: async (el, map, donnees, k) => {
        telecharger(planche(el, map, donnees, k).toDataURL("image/png"), `otd_${el.dataset.territoire}_${el.dataset.code}.png`);
        await delai(150); // Chrome ignore des téléchargements trop rapprochés
      },
    }));
  }

  function exporter() {
    const format = document.getElementById("format-export").value;
    if (format === "pdf") return exporterPDF();
    if (format === "png") return exporterPNG();
    if (format === "csv") telecharger(`/api/export.csv?${parametresSelection()}`, "");
  }

  /* ---------- Enregistrer une sélection dans son compte ---------- */

  const adresseSelection = () => `/?${parametresSelection()}`;
  const allerSeConnecter = (page = "/connexion") =>
    window.location.assign(`${page}?suite=${encodeURIComponent(adresseSelection())}`);

  function brancherCompte() {
    const dialogue = document.getElementById("dialogue-selection");
    const nom = document.getElementById("nom-selection");
    const erreur = dialogue.querySelector(".dialogue-erreur");
    const valider = dialogue.querySelector('[type="submit"]');
    document.addEventListener("click", (e) => {
      const lien = e.target.closest("[data-suite]");
      if (lien) { e.preventDefault(); allerSeConnecter(lien.getAttribute("href")); } // retrouve la sélection après connexion
      if (!e.target.closest("#enregistrer")) return;
      if (document.body.dataset.connecte !== "1") return allerSeConnecter();
      nom.value = "";
      erreur.hidden = true;
      dialogue.showModal();
    });
    dialogue.querySelector("[data-fermer]").addEventListener("click", () => dialogue.close());
    dialogue.querySelector("form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const p = parametresSelection();
      valider.disabled = true;
      try {
        const reponse = await fetch("/compte/selections", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ nom: nom.value, territoire: p.get("territoire"), axes: p.getAll("axe"), cartes: p.getAll("carte") }),
        });
        if (reponse.status === 401) return allerSeConnecter();
        if (!reponse.ok) throw new Error((await reponse.json()).erreur);
        dialogue.close();
        const bouton = document.getElementById("enregistrer");
        bouton.textContent = "Sélection enregistrée";
        setTimeout(() => (bouton.textContent = "Enregistrer cette sélection"), 2500);
      } catch (err) {
        erreur.textContent = err.message || "L’enregistrement a échoué. Réessayez dans un instant.";
        erreur.hidden = false;
      } finally {
        valider.disabled = false;
      }
    });
  }

  /* ---------- Démarrage ---------- */

  document.addEventListener("DOMContentLoaded", () => {
    if (RAPPORT) {
      // les polices d'abord : les graphiques mesurent leurs libellés
      document.fonts.ready.then(() => initialiser(document)).finally(() => {
        window.otdPret = true;
        if (document.body.dataset.imprimer) setTimeout(() => window.print(), 300);
      });
      return;
    }
    brancherFiltres();
    brancherCompte();
    initialiser(document.getElementById("contenu"));
    document.body.addEventListener("htmx:beforeSwap", (e) => { if (e.detail.target.id === "contenu") detruire(); });
    document.body.addEventListener("htmx:afterSettle", (e) => { if (e.detail.target.id === "contenu") initialiser(e.detail.target); });
    window.addEventListener("resize", () => graphiques.forEach((c) => c.resize()));
  });
})();
