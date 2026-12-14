// Pages de compte : contrôle des champs, envoi à notre serveur (routes_comptes.py), messages.
(function () {
  "use strict";

  const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  const regles = {
    longueur: (v) => v.length >= 12,
    complexite: (v) => /[A-Z]/.test(v) && /\d/.test(v) && /[^A-Za-z0-9]/.test(v),
  };
  let jeton = ""; // jeton du lien « nouveau mot de passe », gardé seulement en mémoire

  function afficherEtape(nom) {
    document.querySelectorAll("[data-etape]").forEach((e) => { e.hidden = e.dataset.etape !== nom; });
  }

  function erreur(bloc, message, champ) {
    const zone = bloc.querySelector(".auth-erreur");
    bloc.querySelectorAll("[aria-invalid]").forEach((c) => c.removeAttribute("aria-invalid"));
    zone.hidden = !message;
    zone.textContent = message || "";
    if (champ) { champ.setAttribute("aria-invalid", "true"); champ.focus(); }
    return !message;
  }

  function valider(form) {
    for (const champ of form.querySelectorAll("input[required]")) {
      if (!champ.value.trim()) return erreur(form, "Merci de remplir tous les champs.", champ);
      if (champ.type === "email" && !EMAIL.test(champ.value.trim())) return erreur(form, "Cette adresse e-mail ne semble pas valide.", champ);
      if (champ.hasAttribute("data-regles") && !Object.values(regles).every((r) => r(champ.value)))
        return erreur(form, "Le mot de passe ne respecte pas les règles indiquées.", champ);
    }
    return erreur(form, "");
  }

  /** Appelle le serveur ; lève une erreur dont le message peut être affiché. */
  async function envoyer(url, corps, methode = "POST") {
    let reponse;
    try {
      reponse = await fetch(url, { method: methode, headers: { "Content-Type": "application/json" }, body: JSON.stringify(corps || {}) });
    } catch {
      throw new Error("Connexion impossible. Vérifiez votre réseau et réessayez.");
    }
    const donnees = await reponse.json().catch(() => ({}));
    if (!reponse.ok) throw new Error(donnees.erreur || "La demande a échoué. Réessayez dans un instant.");
    return donnees;
  }

  /** Désactive le bouton pendant la tâche et affiche l'erreur éventuelle dans le bloc. */
  async function executer(bouton, bloc, tache) {
    bouton.disabled = true;
    try { await tache(); } catch (e) { erreur(bloc, e.message); } finally { bouton.disabled = false; }
  }

  function suivre(r) {
    if (r.aller) window.location.assign(r.aller);
    else if (r.etape) afficherEtape(r.etape);
  }

  /** Lien reçu par e-mail : Supabase place le résultat après le # de l'adresse, qui n'est jamais envoyé au serveur. */
  function lireRetour() {
    const p = new URLSearchParams(window.location.hash.slice(1));
    history.replaceState(null, "", window.location.pathname); // le jeton ne reste pas dans l'historique
    jeton = p.get("access_token") || "";
    if (!jeton) return afficherEtape("invalide");
    afficherEtape(p.get("type") === "recovery" ? "formulaire" : "confirme");
  }

  document.addEventListener("DOMContentLoaded", () => {
    if (window.location.pathname === "/auth/retour") lireRetour();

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
    if (form) {
      form.addEventListener("input", () => erreur(form, ""));
      form.addEventListener("submit", (ev) => {
        ev.preventDefault();
        if (!valider(form)) return;
        const corps = Object.fromEntries(new FormData(form));
        corps.rester_connecte = form.querySelector('[name="rester_connecte"]')?.checked || false;
        if (jeton) corps.jeton = jeton;
        const cible = document.querySelector("[data-email]");
        if (cible) cible.textContent = corps.email.trim();
        executer(form.querySelector('[type="submit"]'), form, async () => suivre(await envoyer(form.dataset.action, corps)));
      });
    }

    document.querySelector("[data-retour]")?.addEventListener("click", () => afficherEtape("formulaire"));
    const renvoyer = document.querySelector("[data-renvoyer]");
    renvoyer?.addEventListener("click", async () => {
      const bloc = renvoyer.closest(".auth-etape");
      await executer(renvoyer, bloc, async () => {
        await envoyer("/compte/renvoi", { email: form.querySelector("[type=email]").value });
        erreur(bloc, "");
        renvoyer.textContent = "E-mail renvoyé";
      });
    });

    // Espace personnel
    const page = document.querySelector(".auth-colonne");
    const sortir = document.querySelector("[data-deconnexion]");
    sortir?.addEventListener("click", () => executer(sortir, page, async () => suivre(await envoyer("/compte/deconnexion"))));
    document.querySelectorAll("[data-supprimer]").forEach((b) => b.addEventListener("click", () => {
      if (!window.confirm(`Supprimer la sélection « ${b.dataset.nom} » ?`)) return;
      executer(b, page, async () => {
        await envoyer(`/compte/selections/${b.dataset.supprimer}`, null, "DELETE");
        window.location.reload();
      });
    }));
  });
})();
