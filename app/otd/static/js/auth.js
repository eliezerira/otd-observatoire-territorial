// Pages d'authentification : comportement visuel uniquement.
// Aucune donnée n'est envoyée : la vraie authentification viendra avec le back-end.
(function () {
  "use strict";

  const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  const regles = {
    longueur: (v) => v.length >= 12,
    complexite: (v) => /[A-Z]/.test(v) && /\d/.test(v) && /[^A-Za-z0-9]/.test(v),
  };

  function afficherEtape(nom) {
    document.querySelectorAll("[data-etape]").forEach((e) => { e.hidden = e.dataset.etape !== nom; });
  }

  function erreur(form, message, champ) {
    const zone = form.querySelector(".auth-erreur");
    form.querySelectorAll("[aria-invalid]").forEach((c) => c.removeAttribute("aria-invalid"));
    zone.hidden = !message;
    zone.textContent = message || "";
    if (champ) { champ.setAttribute("aria-invalid", "true"); champ.focus(); }
    return !message;
  }

  function valider(form) {
    for (const champ of form.querySelectorAll("input[required]")) {
      if (champ.type === "checkbox" && !champ.checked) return erreur(form, "Merci d’accepter les conditions d’utilisation.", champ);
      if (champ.type !== "checkbox" && !champ.value.trim()) return erreur(form, "Merci de remplir tous les champs obligatoires.", champ);
      if (champ.type === "email" && !EMAIL.test(champ.value.trim())) return erreur(form, "Cette adresse e-mail ne semble pas valide.", champ);
      if (champ.hasAttribute("data-regles") && !Object.values(regles).every((r) => r(champ.value)))
        return erreur(form, "Le mot de passe ne respecte pas les règles indiquées.", champ);
    }
    return erreur(form, "");
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll(".auth-afficher").forEach((b) => {
      b.addEventListener("click", () => {
        const champ = document.getElementById(b.getAttribute("aria-controls"));
        const visible = champ.type === "password";
        champ.type = visible ? "text" : "password";
        b.textContent = visible ? "Masquer" : "Afficher";
      });
    });

    const mdp = document.querySelector("[data-regles]");
    if (mdp) {
      mdp.addEventListener("input", () => {
        for (const [nom, test] of Object.entries(regles)) {
          document.querySelector(`[data-regle="${nom}"]`).classList.toggle("ok", test(mdp.value));
        }
      });
    }

    const form = document.querySelector(".auth-form");
    if (!form) return;
    form.addEventListener("submit", (ev) => {
      ev.preventDefault();
      if (!valider(form)) return;
      if (form.dataset.auth === "connexion") {
        window.location.href = "/";
        return;
      }
      const email = form.querySelector("input[type=email]").value.trim();
      const cible = document.querySelector("[data-email]");
      if (cible) cible.textContent = email;
      afficherEtape("envoye");
    });

    const retour = document.querySelector("[data-retour]");
    if (retour) retour.addEventListener("click", () => afficherEtape("formulaire"));
    const renvoyer = document.querySelector("[data-renvoyer]");
    if (renvoyer) renvoyer.addEventListener("click", () => { renvoyer.textContent = "E-mail renvoyé"; renvoyer.disabled = true; });
  });
})();
