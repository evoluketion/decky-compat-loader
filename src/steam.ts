import { ShortcutSpec } from "./backend";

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
