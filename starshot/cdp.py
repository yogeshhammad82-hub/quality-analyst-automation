"""Attach to an already-running Brave instead of launching a fresh one.

Chrome/Brave only exposes its DevTools port if it was STARTED with
`--remote-debugging-port=<port>`. You can't bolt that onto an instance that's
already running without that flag, so the flow is:

  1. If something is already answering on the debug port -> use it (the
     user's normal Brave window stays open, we just open a new tab in it).
  2. Else if Brave is running WITHOUT the flag -> ask to restart it with the
     flag (one-time; after that the user can always start Brave this way).
  3. Else (Brave not running at all) -> launch it fresh with the flag.
"""
import subprocess
import time
import urllib.request


def cdp_available(url, timeout=2):
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/json/version", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def _default_profile_name(profile_root):
    """Which sub-profile was used last (the user's real daily profile)."""
    import json
    import os
    try:
        with open(os.path.join(profile_root, "Local State"), encoding="utf-8") as f:
            last = json.load(f).get("profile", {}).get("last_used")
        if last:
            return last
    except Exception:
        pass
    return "Default"


def _brave_running():
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq brave.exe"],
                             capture_output=True, text=True, timeout=10)
        return "brave.exe" in (out.stdout or "")
    except Exception:
        return False


def ensure_brave_debug(cfg, pause_fn):
    """Return a reachable CDP URL, launching/restarting Brave as needed."""
    port = cfg.get("cdp_port", 9222)
    url = cfg.get("cdp_url", f"http://127.0.0.1:{port}")

    # the port can take a few seconds to answer right after a (re)launch;
    # don't mistake a slow port for a missing flag
    for _ in range(6):
        if cdp_available(url):
            print(f"Found Brave already listening on {url} -- attaching to it.")
            return url
        time.sleep(1)

    if _brave_running():
        print("Brave is running but WITHOUT remote debugging enabled.")
        print("Chromium can't add the debug port to an instance that's already open --")
        print("Brave needs to be restarted (once) with that flag.")
        pause_fn("Press Enter to close Brave and relaunch it with debugging on "
                 "(your tabs/session are unaffected -- same profile), or Ctrl+C to cancel: ")
        subprocess.run(["taskkill", "/IM", "brave.exe", "/F"], capture_output=True)
        # wait until the process is really gone, else the relaunch may race it
        for _ in range(15):
            if not _brave_running():
                break
            time.sleep(1)
        time.sleep(1)

    exe = cfg.get("executable_path")
    profile = cfg.get("browser_profile_dir")
    if not exe:
        raise RuntimeError("config.executable_path not set; cannot launch Brave.")
    prof_name = cfg.get("profile_directory") or _default_profile_name(profile)
    print(f"Launching Brave with remote debugging on port {port} (profile: {prof_name})...")
    subprocess.Popen([exe, f"--remote-debugging-port={port}",
                      f"--user-data-dir={profile}",
                      f"--profile-directory={prof_name}",
                      "--restore-last-session",
                      # keep the task tab awake: no background timer throttling,
                      # so the site's counter and our pacing stay accurate
                      "--disable-background-timer-throttling",
                      "--disable-renderer-backgrounding",
                      "--disable-backgrounding-occluded-windows"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(30):
        if cdp_available(url):
            return url
        time.sleep(1)
    raise RuntimeError(f"Timed out waiting for Brave's debug port at {url}.")
