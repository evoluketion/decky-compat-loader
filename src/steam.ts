import { ShortcutSpec } from "./backend";

interface AppDetails {
  strCompatToolName?: string;
}

export const shortcutExists = (appid: number | null): appid is number =>
  appid != null && !!window.appStore?.GetAppOverviewByAppID(appid);

/**
 * Returns the app id of a shortcut launching the APK, creating one if Steam has none.
 * A shortcut found already keeps its compatibility tool, because each Lepton keeps its own app data.
 */
export async function ensureShortcut(spec: ShortcutSpec): Promise<number> {
  const found = spec.existing.find(shortcutExists);
  if (found != null) return found;
  const apps = SteamClient.Apps;
  const appid = Number(await apps.AddShortcut(spec.name, spec.exe, spec.startDir, spec.launchOptions));
  if (!appid) throw new Error("Steam did not create the shortcut");
  // new shortcuts are named after the file until renamed
  apps.SetShortcutName(appid, spec.name);
  if (spec.launchOptions) apps.SetShortcutLaunchOptions(appid, spec.launchOptions);
  apps.SpecifyCompatTool(appid, spec.compatTool);
  return appid;
}

export function setShortcutTool(appid: number | null, tool: string) {
  if (shortcutExists(appid)) SteamClient.Apps.SpecifyCompatTool(appid, tool);
}

export function removeShortcut(appid: number | null) {
  if (shortcutExists(appid)) SteamClient.Apps.RemoveShortcut(appid);
}

/** The app's details as Steam has them now, or null when Steam has no such app. */
function appDetails(appid: number): Promise<AppDetails | null> {
  return new Promise((resolve) => {
    let handle: { unregister: () => void } | undefined;
    const timer = setTimeout(() => {
      handle?.unregister();
      resolve(null);
    }, 5000);
    handle = SteamClient.Apps.RegisterForAppDetails(appid, (details: AppDetails) => {
      clearTimeout(timer);
      setTimeout(() => handle?.unregister(), 0);
      resolve(details);
    });
  });
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** True once Steam has loaded its library, which it does a little after the plugin loads at startup. */
export async function waitForLibrary(timeoutMs = 3 * 60 * 1000): Promise<boolean> {
  const loaded = () =>
    ((window as { collectionStore?: { allAppsCollection?: { allApps?: unknown[] } } }).collectionStore
      ?.allAppsCollection?.allApps?.length ?? 0) > 0;
  for (let waited = 0; waited < timeoutMs; waited += 1000) {
    if (loaded()) return true;
    await sleep(1000);
  }
  return loaded();
}

/** The tool Steam has the app set to: "" for none, null when Steam has no such app, undefined when unknown. */
export async function compatToolOf(appid: number): Promise<string | null | undefined> {
  if (!window.appStore?.GetAppOverviewByAppID(appid)) return null;
  const name = (await appDetails(appid))?.strCompatToolName;
  return typeof name === "string" ? name : undefined;
}

/**
 * Moves a shortcut or game from one compatibility tool to another. Steam drops an app's tool when given one it
 * doesn't know, so the change is checked, and undone if it didn't take.
 * "skipped" means Steam has no such app or it isn't set to `from`; "unknown" that Steam didn't say which tool
 * it has.
 */
export async function moveCompatTool(
  appid: number,
  from: string,
  to: string,
): Promise<"moved" | "skipped" | "failed" | "unknown"> {
  const current = await compatToolOf(appid);
  if (current === undefined) return "unknown";
  if (current !== from) return "skipped";
  SteamClient.Apps.SpecifyCompatTool(appid, to);
  for (let i = 0; i < 20; i++) {
    await sleep(500);
    const name = (await appDetails(appid))?.strCompatToolName;
    if (name === to) return "moved";
    if (name !== from) break;
  }
  SteamClient.Apps.SpecifyCompatTool(appid, from);
  return "failed";
}
