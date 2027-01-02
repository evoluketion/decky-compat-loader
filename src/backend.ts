import { call } from "@decky/api";

export type ComponentKey = "proton" | "turnip" | "lepton14";

export interface Release {
  tag: string;
  version: string;
  name: string;
  prerelease: boolean;
  published: string | null;
  page: string;
  asset: string;
  size: number;
}

export interface Installed {
  version: string;
  name: string;
  path: string;
}

export interface Progress {
  stage: "connecting" | "downloading" | "verifying" | "installing" | "done" | "cancelled" | "error";
  done: number;
  total: number;
}

// Something outside the plugin the component needs, such as a Steam app.
export interface Prerequisite {
  label: string;
  installed: boolean;
  url: string;
}

// The Lepton 14 build the installed Lepton 14 (DCL-Armada) was tested with, and the copy of it the tool runs
export interface LeptonState {
  // unmanaged: the tool names no tested build; kept: the copy exists; keeping: Steam has the tested build
  // and the copy is being made; untested: Steam has another build; missing: no Lepton 14 at all
  state: "unmanaged" | "kept" | "keeping" | "untested" | "missing";
  tested: { version: string; images: string } | null;
  steam: { version: string | null; images: string | null; settled: boolean } | null;
  steam_untested: boolean;
  // [depot id, manifest id, installed bytes or 0] for each part of the tested build
  depots: [number, string, number][];
  busy: boolean;
  error: string | null;
}

// What the Android home screen shows while a Lepton 14 app loads; only choices that have an image are listed
export type Wallpaper = "lepton" | "armada" | "steamos" | "android";
export interface WallpaperState {
  options: Wallpaper[];
  current: Wallpaper;
}

export interface ComponentState {
  key: ComponentKey;
  label: string;
  repo: string;
  target: string;
  installed: Installed[];
  current: string | null;
  latest: Release | null;
  update_available: boolean;
  latest_installed: boolean;
  allow_prerelease: boolean;
  error: string | null;
  busy: boolean;
  progress: Progress | null;
  prerequisite: Prerequisite | null;
  lepton: LeptonState | null;
  // null when the installed tool can't change it
  wallpaper: WallpaperState | null;
}

export type State = Record<ComponentKey, ComponentState>;

export const getState = () => call<[], State>("get_state");
export const checkUpdates = () => call<[], State>("check_updates");
export const setAllowPrerelease = (key: ComponentKey, value: boolean) =>
  call<[ComponentKey, boolean], State>("set_allow_prerelease", key, value);
export const install = (key: ComponentKey) => call<[ComponentKey], State>("install", key);
// component and app keys
export const installAll = (keys: string[]) => call<[string[]], State>("install_all", keys);
export const removeOldVersions = (key: ComponentKey) =>
  call<[ComponentKey], State>("remove_old_versions", key);
export const setLeptonWallpaper = (choice: Wallpaper) => call<[Wallpaper], State>("set_lepton_wallpaper", choice);
export const leptonDownloadStarted = () => call<[], State>("lepton_download_started");
export const leptonDownloadFailed = (error: string) => call<[string], State>("lepton_download_failed", error);
export const leptonDownloadProgress = (depot: number) => call<[number], number>("lepton_download_progress", depot);
export const finishLeptonDownload = (folders: string[]) =>
  call<[string[]], State>("finish_lepton_download", folders);
// Games to move from the Lepton 14 tool's old name to the new one; ready once Steam has started with the new one
export interface LeptonRename {
  ready: boolean;
  from: string;
  to: string;
  appids: number[];
}
export const leptonRenameState = () => call<[], LeptonRename | null>("lepton_rename_state");
export const finishLeptonRename = () => call<[], State>("finish_lepton_rename");
export const leptonRenameLog = (text: string) => call<[string], void>("lepton_rename_log", text);
export const cancelInstall = (key: ComponentKey) => call<[ComponentKey], State>("cancel_install", key);

export interface AppRelease extends Release {
  digest: string | null;
}

export interface AppState {
  id: string;
  key: string;
  name: string;
  repo: string;
  pattern: string;
  dir: string;
  path: string;
  // "current" means the file on disk is the one this plugin installed
  status: "missing" | "current" | "unknown";
  current: string | null;
  latest: AppRelease | null;
  update_available: boolean;
  allow_prerelease: boolean;
  compat_tool: string;
  // whether Lepton 14 gives the app the bottom screen; null without a second screen or a tool that can use it
  second_screen: boolean | null;
  // id of the Vulkan driver Lepton 14 gives the app, "" for the system's
  driver: string;
  // Steam app id of the app's shortcut, as last recorded; Steam may have dropped it since
  shortcut: number | null;
  error: string | null;
  busy: boolean;
  progress: Progress | null;
}

export interface CompatTool {
  name: string;
  // the name to give Steam, which is the Lepton 14 tool's old name until Steam has started with the new one
  steam_name: string;
  label: string;
  available: boolean;
}

export interface VulkanDriver {
  id: string;
  name: string;
}

export interface AppsState {
  default_dir: string;
  apps: AppState[];
  // the Vulkan drivers the installed Lepton 14 tool was tested with
  drivers: VulkanDriver[];
  compat_tools: CompatTool[];
}

export interface ShortcutSpec {
  name: string;
  exe: string;
  startDir: string;
  launchOptions: string;
  compatTool: string;
  existing: number[];
}

export interface AppsResult {
  error: string | null;
  state: AppsState;
}

export interface Preview {
  error: string | null;
  release: AppRelease | null;
}

export const getAppsState = () => call<[], AppsState>("get_apps_state");
export const previewApp = (repo: string, pattern: string, allowPrerelease: boolean, source: string) =>
  call<[string, string, boolean, string], Preview>("preview_app", repo, pattern, allowPrerelease, source);
export const addApp = (
  repo: string, pattern: string, name: string, folder: string, source: string, allowPrerelease: boolean,
) =>
  call<[string, string, string, string, string, boolean], AppsResult>(
    "add_app", repo, pattern, name, folder, source, allowPrerelease);
export const editApp = (id: string, repo: string, pattern: string, source: string) =>
  call<[string, string, string, string], AppsResult>("edit_app", id, repo, pattern, source);
export const removeApp = (id: string, deleteFiles: boolean) =>
  call<[string, boolean], AppsResult>("remove_app", id, deleteFiles);
export const browseStart = (folder: string) => call<[string], string>("browse_start", folder);
export const setAndroidDir = (folder: string) => call<[string], AppsResult>("set_android_dir", folder);
export const setAppPrerelease = (id: string, value: boolean) =>
  call<[string, boolean], AppsState>("set_app_prerelease", id, value);
export const installApp = (id: string) => call<[string], AppsState>("install_app", id);
export const cancelApp = (id: string) => call<[string], AppsState>("cancel_app", id);
export const shortcutSpec = (id: string) => call<[string], ShortcutSpec | null>("shortcut_spec", id);
export const setAppShortcut = (id: string, appid: number | null) =>
  call<[string, number | null], AppsState>("set_app_shortcut", id, appid);
export const setAppCompatTool = (id: string, tool: string) =>
  call<[string, string], AppsState>("set_app_compat_tool", id, tool);
export const setAppSecondScreen = (id: string, value: boolean) =>
  call<[string, boolean], AppsState>("set_app_second_screen", id, value);

export const setAppDriver = (id: string, driver: string) =>
  call<[string, string], AppsResult>("set_app_driver", id, driver);
export interface GithubStatus {
  // epoch seconds; checks are paused until then
  rate_limited_until: number | null;
}

export const getGithubStatus = () => call<[], GithubStatus>("get_github_status");

export interface NotedRelease {
  tag: string;
  version: string;
  name: string;
  prerelease: boolean;
  published: string | null;
  // markdown
  body: string;
  // the body was too long and its end is missing
  cut: boolean;
}

export interface ReleaseNotes {
  // each version after the installed one, newest first
  releases: NotedRelease[];
  // false when the installed version isn't in the project's release list, so some may be missing
  complete: boolean;
  // the version to install is not newer than the installed one
  older: boolean;
  current: string | null;
  error: string | null;
}

/** key is a component's key, an app's key, or "plugin". */
export const getReleaseNotes = (key: string) => call<[string], ReleaseNotes>("get_release_notes", key);

export interface SelfRelease {
  version: string;
  tag: string;
  url: string;
  size: number;
  hash: string;
}

export interface SelfState {
  enabled: boolean;
  current: string | null;
  latest: SelfRelease | null;
  update_available: boolean;
  allow_prerelease: boolean;
  error: string | null;
}

export const getSelfState = () => call<[], SelfState>("get_self_state");
export const setSelfPrerelease = (value: boolean) => call<[boolean], SelfState>("set_self_prerelease", value);
export const checkSelfUpdate = () => call<[], SelfState>("check_self_update");

// Decky Loader's own websocket router; its store installs plugins through it too
declare global {
  // eslint-disable-next-line no-var
  var DeckyBackend: { call<A extends unknown[], R>(route: string, ...args: A): Promise<R> };
}

const INSTALL_TYPE_UPDATE = 2;

/**
 * Hands the release zip to Decky, which asks the user to confirm, checks the SHA-256,
 * replaces the plugin folder and reloads it. Settings live outside that folder and are kept.
 * Decky finds the installed copy by its plugin.json name, so `name` must be the manifest's.
 */
export const installSelfUpdate = (name: string, release: SelfRelease) =>
  window.DeckyBackend.call<[string, string, string, string, number], void>(
    "utilities/install_plugin",
    release.url,
    name,
    release.version,
    release.hash,
    INSTALL_TYPE_UPDATE,
  );
