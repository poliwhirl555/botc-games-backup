(() => {
  (function() {
    const ua = navigator.userAgent;
    let browserName = "Unknown";
    let browserVersion = 0;
    let isSupported = true;
    const chromeMatch = ua.match(/Chrome\/(\d+)/);
    const edgeMatch = ua.match(/Edg\/(\d+)/);
    const safariMatch = ua.match(/Version\/(\d+\.\d+).*Safari/);
    const firefoxMatch = ua.match(/Firefox\/(\d+)/);
    if (edgeMatch) {
      browserName = "Edge";
      browserVersion = parseInt(edgeMatch[1]);
      isSupported = browserVersion >= 95;
    } else if (chromeMatch && !ua.includes("Edg")) {
      browserName = "Chrome";
      browserVersion = parseInt(chromeMatch[1]);
      isSupported = browserVersion >= 95;
    } else if (safariMatch) {
      browserName = "Safari";
      browserVersion = parseFloat(safariMatch[1]);
      isSupported = browserVersion >= 15.4;
    } else if (firefoxMatch) {
      browserName = "Firefox";
      browserVersion = parseInt(firefoxMatch[1]);
      isSupported = browserVersion >= 95;
    }
    if (!isSupported) {
      const unsupportedDiv = document.getElementById("unsupported-browser");
      const versionSpan = document.getElementById("detected-version");
      if (unsupportedDiv && versionSpan) {
        unsupportedDiv.style.display = "block";
        versionSpan.textContent = browserName + " " + browserVersion;
      }
      document.documentElement.dataset.unsupportedBrowser = "";
      return;
    }
  })();
})();
