(function () {
  "use strict";

  function isPsdFileName(fileName) {
    return /\.psd$/i.test(fileName || "");
  }

  function applyAcceptAttribute(root) {
    (root || document).querySelectorAll('input[type="file"][name$="-psd_file"]').forEach(function (input) {
      input.setAttribute("accept", ".psd");
    });
  }

  document.addEventListener(
    "change",
    function (event) {
      var input = event.target;
      if (!input || input.type !== "file") return;
      if (!input.name || !input.name.endsWith("-psd_file")) return;

      var file = input.files && input.files[0];
      if (!file) return;

      if (!isPsdFileName(file.name)) {
        alert("Only .psd files are allowed.");
        input.value = "";
      }
    },
    true
  );

  document.addEventListener("DOMContentLoaded", function () {
    applyAcceptAttribute(document);
  });

  var observer = new MutationObserver(function () {
    applyAcceptAttribute(document);
  });

  observer.observe(document.documentElement, { childList: true, subtree: true });
})();
