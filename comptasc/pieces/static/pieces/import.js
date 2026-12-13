// Réduit les photos avant l'envoi (connexion 3G) : 1600 px au plus, JPEG qualité 0,7.
(function () {
  const form = document.getElementById("form-import");
  if (!form) return;
  const champ = form.querySelector('input[type="file"]');
  const bouton = document.getElementById("bouton-import");
  const info = document.getElementById("info-fichiers");

  function reduire(fichier) {
    if (!fichier.type.startsWith("image/") || fichier.size < 300 * 1024) return Promise.resolve(fichier);
    return new Promise(function (resolve) {
      const img = new Image();
      img.onload = function () {
        const echelle = Math.min(1, 1600 / Math.max(img.width, img.height));
        const canvas = document.createElement("canvas");
        canvas.width = Math.round(img.width * echelle);
        canvas.height = Math.round(img.height * echelle);
        canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
        canvas.toBlob(function (blob) {
          URL.revokeObjectURL(img.src);
          if (!blob || blob.size >= fichier.size) return resolve(fichier);
          const nom = fichier.name.replace(/\.[^.]+$/, "") + ".jpg";
          resolve(new File([blob], nom, { type: "image/jpeg" }));
        }, "image/jpeg", 0.7);
      };
      img.onerror = function () { resolve(fichier); };
      img.src = URL.createObjectURL(fichier);
    });
  }

  champ.addEventListener("change", async function () {
    if (!champ.files.length || typeof DataTransfer === "undefined") return;
    bouton.disabled = true;
    const avant = Array.from(champ.files).reduce((t, f) => t + f.size, 0);
    const reduits = await Promise.all(Array.from(champ.files).map(reduire));
    const dt = new DataTransfer();
    reduits.forEach((f) => dt.items.add(f));
    champ.files = dt.files;
    const apres = reduits.reduce((t, f) => t + f.size, 0);
    if (info) info.textContent = reduits.length + " pièce(s), " + Math.round(apres / 1024) + " Ko à envoyer" +
      (apres < avant ? " (au lieu de " + Math.round(avant / 1024) + " Ko)" : "") + ".";
    bouton.disabled = false;
  });

  form.addEventListener("submit", function () {
    bouton.disabled = true;
    bouton.textContent = "Lecture des pièces en cours…";
  });
})();
