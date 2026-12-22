import { toaster } from "@decky/api";
import {
  LeptonState,
  Progress,
  State,
  finishLeptonDownload,
  finishLeptonRename,
  leptonDownloadFailed,
  leptonDownloadProgress,
  leptonDownloadStarted,
  leptonRenameLog,
  leptonRenameState,
} from "./backend";
import { compatToolOf, moveCompatTool, waitForLibrary } from "./steam";

const LEPTON_APPID = 5181730;
// Steam prints "Downloading depot ..." within a second when it is online
const START_TIMEOUT_MS = 60 * 1000;
const DOWNLOAD_TIMEOUT_MS = 60 * 60 * 1000;
const POLL_MS = 1000;

// The download's progress, for the panel, which can close and reopen while it runs. "downloading" counts the
// bytes Steam has written against the build's installed size; "installing" is the backend keeping the copy.
let stage: Progress | null = null;
const listeners = new Set<(stage: Progress | null) => void>();

function setStage(next: Progress | null) {
  stage = next;
  listeners.forEach((listener) => listener(next));
}

export function downloadStage() {
  return stage;
}

export function onDownloadStage(listener: (stage: Progress | null) => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/**
 * Downloads one depot of Lepton 14 at the given manifest through Steam's console, as `download_depot` does when
 * typed there, and resolves to the folder Steam reports it in.
 */
function downloadDepot(depot: number, manifest: string, onStart: () => void): Promise<string> {
  return new Promise((resolve, reject) => {
    let timer = setTimeout(
      () => finish(new Error("Steam did not start the download. Check that Steam is online.")),
      START_TIMEOUT_MS,
    );
    const spew = SteamClient.Console.RegisterForSpewOutput(({ spew: line }) => {
      const begin = line.match(/^Downloading depot (\d+) \(\d+ files, (\d+) MB\)/);
      if (begin && Number(begin[1]) === depot) {
        clearTimeout(timer);
        timer = setTimeout(() => finish(new Error("Steam's download did not finish within an hour.")), DOWNLOAD_TIMEOUT_MS);
        onStart();
        return;
      }
      // Depot download complete : "/home/u/.local/share/Steam/steamrtarm64\steamapps\content\app_5181730\depot_5181731" (manifest 603934759608677218)
      const done = line.match(/^Depot download complete : "(.+)" \(manifest (\d+)\)/);
      if (done && done[2] === manifest && done[1].replace(/\\/g, "/").endsWith(`/depot_${depot}`)) {
        finish(null, done[1]);
        return;
      }
      if (/^Depot download failed|^Depot .*(fail|error|denied)|download_depot.*(fail|error|invalid|usage)/i.test(line)) {
        finish(new Error(line.trim()));
      }
    });
    function finish(error: Error | null, folder?: string) {
      clearTimeout(timer);
      spew.unregister();
      if (error) reject(error);
      else resolve(folder!);
    }
    SteamClient.Console.ExecCommand(`download_depot ${LEPTON_APPID} ${depot} ${manifest}`);
  });
}

/** Downloads the tested Lepton 14 build through Steam and has the backend keep it as the copy apps run. */
export async function downloadTestedLepton(lepton: LeptonState, onState: (s: State) => void) {
  if (stage || !lepton.tested || lepton.depots.length === 0) return;
  const version = lepton.tested.version;
  // without every depot's size the bar has no end, and shows as busy
  const total = lepton.depots.every(([, , size]) => size > 0)
    ? lepton.depots.reduce((sum, [, , size]) => sum + size, 0)
    : 0;
  let before = 0;
  let poll: ReturnType<typeof setInterval> | undefined;
  setStage({ stage: "downloading", done: 0, total });
  try {
    onState(await leptonDownloadStarted());
    const folders: string[] = [];
    let current = 0;
    for (const [depot, manifest, size] of lepton.depots) {
      const base = before;
      current = depot;
      const start = () => {
        poll = setInterval(async () => {
          const written = Math.min(await leptonDownloadProgress(depot), size || Infinity);
          // a reply that arrives after this depot finished must not move the bar
          if (current === depot && stage?.stage === "downloading") {
            setStage({ stage: "downloading", done: base + written, total });
          }
        }, POLL_MS);
      };
      try {
        folders.push(await downloadDepot(depot, manifest, start));
      } finally {
        clearInterval(poll);
      }
      current = 0;
      before += size;
      setStage({ stage: "downloading", done: before, total });
    }
    setStage({ stage: "installing", done: 0, total: 0 });
    const next = await finishLeptonDownload(folders);
    onState(next);
    const error = next.lepton14.lepton?.error;
    toaster.toast(
      error
        ? { title: "Lepton 14 download failed", body: error }
        : { title: `Lepton 14 ${version} ready`, body: "Apps run the tested build from now on" },
    );
  } catch (exc) {
    const message = exc instanceof Error ? exc.message : String(exc);
    onState(await leptonDownloadFailed(message));
    toaster.toast({ title: "Lepton 14 download failed", body: message });
  } finally {
    setStage(null);
  }
}

/**
 * Moves Steam's games from the Lepton 14 tool's old name to the new one, once Steam has started with the new
 * one installed, then has the old folder removed. A game whose change doesn't take is put back, and the old
 * folder stays until every game Steam has is off the old name.
 */
export async function renameLeptonTool(): Promise<void> {
  const rename = await leptonRenameState();
  if (!rename?.ready) return;
  if (!(await waitForLibrary())) {
    await leptonRenameLog("Steam's library didn't load; leaving the old Lepton 14 tool for the next start");
    return;
  }
  const results: string[] = [];
  let moved = 0;
  for (const appid of rename.appids) {
    const result = await moveCompatTool(appid, rename.from, rename.to);
    results.push(`${appid} ${result}`);
    if (result === "failed") {
      await leptonRenameLog(`stopped: ${results.join(", ")}`);
      toaster.toast({
        title: "Couldn't move a game to Lepton 14 (DCL-Armada)",
        body: "It stays on Lepton 14 (Armada) for now; restart Steam to try again",
      });
      return;
    }
    if (result === "moved") moved++;
  }
  // nothing Steam has may be left on the old name, or unread, before its folder goes
  for (const appid of rename.appids) {
    const tool = await compatToolOf(appid);
    if (tool === undefined || tool === rename.from) {
      await leptonRenameLog(`not finished, ${appid} is ${tool ?? "unknown"}: ${results.join(", ")}`);
      return;
    }
  }
  await leptonRenameLog(`moved: ${results.join(", ")}`);
  await finishLeptonRename();
  if (moved) {
    toaster.toast({
      title: "Lepton 14 (Armada) is now Lepton 14 (DCL-Armada)",
      body: `${moved} ${moved === 1 ? "game was" : "games were"} moved to the new name`,
    });
  }
}
