
        (function () {
          let mainModuleReady;
          let mainModuleAttempts = 0;
          function loadMainModule() {
            if (mainModuleReady) return mainModuleReady;
            mainModuleReady = new Promise((resolve, reject) => {
              const script = document.createElement("script");
              script.type = "module";
              const modulePath = location.protocol === "file:" ? "./main.js" : "/-OmniRevive-OS/main.js";
              const attempt = mainModuleAttempts++;
              script.src = attempt === 0 ? modulePath : `${modulePath}?attempt=${attempt}`;
              script.onload = resolve;
              script.onerror = () => {
                mainModuleReady = undefined;
                reject(new Error("Control plane module did not load"));
              };
              document.body.appendChild(script);
            });
            return mainModuleReady;
          }

          const preload = () => loadMainModule().catch(() => {});
          if (!window.launchControlPlane) {
            const queueLaunch = (tab) => {
              const status = document.getElementById("workspace-launch-status");
              status.textContent = "";
              if (window.__loadInlineAppBundles) window.__loadInlineAppBundles();
              loadMainModule().then(() => {
                if (window.launchControlPlane === queueLaunch) throw new Error("Workspace launcher unavailable");
                window.launchControlPlane(tab);
              }).catch(() => {
                status.textContent = "Could not load the workspace. Try opening it again.";
              });
            };
            window.launchControlPlane = queueLaunch;
          }
          window.addEventListener("pointerdown", preload, { once: true, passive: true });
          window.addEventListener("keydown", preload, { once: true, passive: true });
          setTimeout(preload, 12000);
        })();
      